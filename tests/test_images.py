"""看像素的几步：去影子、去章色、拉平、认笔迹。用画出来的小图测，不跑识别模型。"""
import cv2
import numpy as np
import pytest

from intake import evidence, imaging


def text_image(text='4.52', w=200, h=60, thick=2, color=(20, 20, 20)):
    img = np.full((h, w, 3), 245, np.uint8)
    cv2.putText(img, text, (20, 42), cv2.FONT_HERSHEY_SIMPLEX, 1.1, color, thick, cv2.LINE_AA)
    return img


def gray(img):
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def test_shadow_is_removed():
    img = text_image(w=600, h=300)
    shaded = img.astype(float)
    shaded[:, 300:] *= .45
    out = imaging.even_light(gray(shaded.astype(np.uint8)))
    assert abs(int(np.median(out[200:290, 20:200])) - int(np.median(out[200:290, 380:580]))) < 8
    assert out[200:290, 380:580].mean() > 235


@pytest.mark.parametrize('ink', [(35, 30, 200), (170, 55, 45)])   # 红章、蓝章（BGR）
def test_stamp_fades_and_print_stays(ink):
    img = text_image(w=400, h=200)
    cv2.circle(img, (300, 100), 50, ink, 12)
    out = imaging.black_only(img)
    ring = np.zeros(out.shape, np.uint8)
    cv2.circle(ring, (300, 100), 50, 1, 6)
    print_dark = out[20:50, 20:110].min()
    assert out[ring > 0].mean() > 150 and print_dark < 60
    mask = imaging.color_ink(img)
    assert mask[ring > 0].mean() > .9 and mask[10:55, 15:115].mean() < .01


def test_yellow_paper_is_not_color_ink():
    img = np.full((200, 400, 3), (205, 235, 245), np.uint8)
    cv2.putText(img, '5.23', (40, 120), cv2.FONT_HERSHEY_SIMPLEX, 2, (25, 25, 25), 3)
    assert imaging.color_ink(img).mean() < .001


def grid_boxes():
    """一张 12 行 5 列的表：每个格子一个文字框。"""
    out = []
    for r in range(12):
        for c, w in enumerate((160, 70, 60, 90, 120)):
            x, y = 100 + 220 * c, 100 + 45 * r
            out.append([[x, y], [x + w + 7 * (r % 4), y], [x + w + 7 * (r % 4), y + 26], [x, y + 26]])
    return np.float32(out)


@pytest.mark.parametrize('angle,corner', [(0, 0), (9, 0), (-11, 0), (6, 45), (-7, -50)])
def test_tilted_and_leaning_tables_are_flattened(angle, corner):
    boxes = grid_boxes()
    w, h = 1300, 750
    M = np.vstack([cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1), [0, 0, 1]])
    P = cv2.getPerspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]), np.float32([[corner, 0], [w - corner / 2, corner / 2], [w, h], [0, h - corner / 3]]))
    seen = imaging.move_points(boxes, P @ M).reshape(-1, 4, 2)
    H, size = imaging.flatten_map(seen, 1600, 1100)
    flat = imaging.move_points(seen, H).reshape(-1, 4, 2)
    rows = flat.mean(1)[:, 1].reshape(12, 5)
    lefts = flat[:, [0, 3], 0].mean(1).reshape(12, 5)
    assert np.ptp(rows, axis=1).max() < 6, '同一行的字应该一样高'
    assert np.ptp(lefts, axis=0).max() < 8, '同一列的字应该左对齐'


def test_too_few_words_leaves_the_picture_alone():
    H, size = imaging.flatten_map(grid_boxes()[:3], 800, 600)
    assert (H == np.eye(3)).all() and size == (800, 600)


def test_crossed_out_number_is_noticed():
    img = text_image()
    clean = evidence.strike(gray(img))
    cv2.line(img, (15, 30), (105, 28), (30, 30, 30), 2)
    assert clean < .3 < .45 < evidence.strike(gray(img[:, :125]))


def test_underline_is_not_a_strike():
    img = text_image()
    cv2.line(img, (15, 56), (105, 56), (30, 30, 30), 2)
    assert evidence.strike(gray(img)) < .3


def test_overwritten_digit_is_taller():
    img = text_image('4.52', w=220)
    even = evidence.uneven(gray(img))
    cv2.putText(img, '8', (118, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.7, (20, 20, 20), 4, cv2.LINE_AA)
    assert even < 1.15 and evidence.uneven(gray(img)) > 1.3


def test_digit_written_over_is_thicker():
    """黑笔在原来的数字上描改：颜色一样、没有划线，只有笔画粗了一截。"""
    img = text_image('4.52', w=220)
    before = evidence.thick(gray(img))
    cv2.putText(img, '3', (70, 42), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (20, 20, 20), 5, cv2.LINE_AA)
    assert before < 1.25 and evidence.thick(gray(img)) > 1.34
    arrow = text_image('4.52', w=220)
    cv2.line(arrow, (120, 18), (120, 42), (20, 20, 20), 8)      # 后面跟着一个粗箭头
    assert evidence.thick(gray(arrow)) > 1.34 and evidence.thick(gray(arrow), 'last') < 1.25


def test_arrow_after_a_number_stands_apart():
    """糊了的小箭头像个 1。真的 1 挨着前一位，箭头前面有空。"""
    one, arrow = np.full((60, 220, 3), 245, np.uint8), np.full((60, 220, 3), 245, np.uint8)
    cv2.putText(one, '21.31', (10, 44), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (20, 20, 20), 2, cv2.LINE_AA)
    cv2.putText(arrow, '21.3', (10, 44), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (20, 20, 20), 2, cv2.LINE_AA)
    cv2.line(arrow, (112, 18), (112, 44), (20, 20, 20), 3, cv2.LINE_AA)
    assert evidence.edge_gaps(gray(one))[1] < .3 < .38 < evidence.edge_gaps(gray(arrow))[1]
    assert evidence.edge_gaps(gray(arrow[:, ::-1]))[0] > .38
    assert evidence.edge_gaps(np.full((30, 60), 250, np.uint8)) == [0, 0]


def test_small_power_is_cut_out():
    img = np.full((60, 200, 3), 245, np.uint8)
    cv2.putText(img, 'x10', (8, 46), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (20, 20, 20), 2, cv2.LINE_AA)
    cv2.putText(img, '9', (72, 24), cv2.FONT_HERSHEY_SIMPLEX, .55, (20, 20, 20), 1, cv2.LINE_AA)
    cv2.putText(img, '/L', (92, 46), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (20, 20, 20), 2, cv2.LINE_AA)
    piece = evidence.small_power(gray(img))
    assert piece is not None and piece.shape[0] < 70
    plain = np.full((60, 200, 3), 245, np.uint8)
    cv2.putText(plain, 'mmol/L', (8, 46), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (20, 20, 20), 2, cv2.LINE_AA)
    assert evidence.small_power(gray(plain)) is None or evidence.small_power(gray(plain)).shape[1] < 90


def test_phone_rotation_mark_is_respected():
    import io

    from PIL import Image
    im = Image.new('RGB', (300, 100), 'white')
    ex = im.getexif()
    ex[0x0112] = 6   # 手机竖着拍，文件里存的是横的
    b = io.BytesIO()
    im.save(b, 'JPEG', exif=ex)
    assert imaging.load(b.getvalue()).shape[:2] == (300, 100)
    big = io.BytesIO()
    Image.new('RGB', (5000, 3000), 'white').save(big, 'JPEG')
    assert max(imaging.load(big.getvalue()).shape) == imaging.MAX_SIDE
