# 外院检验单录入台

病人带来外院的纸质检验单，拍一张照片，程序在本机把它读成表格，护士只对着原图看没把握的几处，第二个人复核后才写进系统。
在 60 张没见过的**合成**单子上，字段读对 <!--n:our.all.right-->0%<!--/n-->，要人看的占 <!--n:our.all.look-->0%<!--/n-->；读错了却没提醒的有 <!--n:our.all.silent-->0<!--/n--> 处（一共 <!--n:our.all.fields-->0<!--/n--> 个字段），同样的考题，用"OCR 加固定位置"这种常见做法有 <!--n:fix.all.silent-->0<!--/n--> 处。
最大的局限：单子全是程序画的，没有用过真实病人的单子，也没接过任何医院的系统。真实单子更杂，上线前必须先和手工录入并行试一段时间。

**不提供诊断。** 程序只把结果和单子上印的参考范围比高低。

![核对台：左边原图，右边表格，黄色是要人看的](docs/img/desk.png)

**想直接点一点：** 下载 [docs/demo.html](docs/demo.html)，双击打开，不用装任何东西，也不联网（识别结果是录好的，页面上写明了）。[一分钟录像](docs/demo.mp4)是真程序跑的。

## 怎么用

1. **录入**的人上传照片。程序先遮住姓名、证件号和电话，再把表格读出来。
2. 没把握的、不合理的排在最前面，每一处都说明为什么要看，旁边就是原图这一格的放大。没错按回车，有错当场改。全部看完、勾上"单子上的人就是眼前这位病人"，才能交出去。
3. **复核**的人再看一遍。有错退回，没错点提交。程序写进系统后马上读回来，逐项核对。
4. 复核的人确认中英文摘要，才能发给病人。

三种角色各能做什么，见 [docs/permissions.md](docs/permissions.md)。

## 成绩

最怕的不是读错，是**读错了还不吭声**。所以头号指标是"悄悄读错"：读错或漏读，而且没有标"要人看"。评分办法在写程序之前就定好并提交了（[docs/scoring.md](docs/scoring.md)），及格线是每千个字段悄悄读错不超过 2 处。考试卷都在程序冻结之后才画，每份只测一次。

![考试卷里的几张：歪斜、模糊、阴影、盖章、手写改数，和一种没见过的版式](docs/img/samples.jpg)

### 一共考了三回，第一回没及格

| 哪一版程序 | 做哪份卷子 | 悄悄读错 | 每千个字段 | 字段读对 | 要人看 | 整张拒读 |
|---|---|--:|--:|--:|--:|--:|
| 第一版 | 第一次考试，60 张 | <!--n:first.all.silent-->0<!--/n--> 处 | <!--n:first.all.per1000-->0<!--/n--> | <!--n:first.all.right-->0%<!--/n--> | <!--n:first.all.look-->0%<!--/n--> | <!--n:first.all.refused-->0<!--/n--> 张 |
| **改后** | **第二次考试，另出的 60 张** | <!--n:our.all.silent-->0<!--/n--> 处 | <!--n:our.all.per1000-->0<!--/n--> | <!--n:our.all.right-->0%<!--/n--> | <!--n:our.all.look-->0%<!--/n--> | <!--n:our.all.refused-->0<!--/n--> 张 |
| 第一版 | 同上 | <!--n:old2.all.silent-->0<!--/n--> 处 | <!--n:old2.all.per1000-->0<!--/n--> | <!--n:old2.all.right-->0%<!--/n--> | <!--n:old2.all.look-->0%<!--/n--> | <!--n:old2.all.refused-->0<!--/n--> 张 |
| **改后** | **加考，另出的 45 张，全是手抖拍糊的** | <!--n:shake.all.silent-->0<!--/n--> 处 | <!--n:shake.all.per1000-->0<!--/n--> | <!--n:shake.all.right-->0%<!--/n--> | <!--n:shake.all.look-->0%<!--/n--> | <!--n:shake.all.refused-->0<!--/n--> 张 |
| 第一版 | 同上 | <!--n:oldshake.all.silent-->0<!--/n--> 处 | <!--n:oldshake.all.per1000-->0<!--/n--> | <!--n:oldshake.all.right-->0%<!--/n--> | <!--n:oldshake.all.look-->0%<!--/n--> | <!--n:oldshake.all.refused-->0<!--/n--> 张 |

- **第一回没及格。** <!--n:first.all.silent-->0<!--/n--> 处里有 <!--n:first.blur.silent-->0<!--/n--> 处出在模糊照片上：手抖把小数点抹掉了，"137.0-147.0"读成"1370-1470"。另外有 <!--n:first.leaks-->0<!--/n--> 张图上的"医保号"没遮住，因为词表里没有这个字头。照着改完，重新冻结，另出新卷。
- **第二回及格，但不全是改得好。** 把第一版拿来做这份新卷，也只悄悄读错 <!--n:old2.all.silent-->0<!--/n--> 处：这份卷子碰巧容易一些。所以又加考了一份专门为难它的。
- **加考。** SHAKE
- 整张拒读的单子，全部字段都算没读对、都算要人看。每回的原始记录都在 [results](results) 里，第一回的原样留在 [results/first_exam](results/first_exam)。

### 和别的做法比（第二次考试的卷子）

| | 悄悄读错 | 每千个字段 | 字段读对 | 要人看 |
|---|--:|--:|--:|--:|
| *考试卷全部 <!--n:our.all.sheets-->60<!--/n--> 张，<!--n:our.all.fields-->0<!--/n--> 个字段* | | | | |
| **本项目** | **<!--n:our.all.silent-->0<!--/n--> 处** | <!--n:our.all.per1000-->0<!--/n--> | <!--n:our.all.right-->0%<!--/n--> | <!--n:our.all.look-->0%<!--/n--> |
| 对照一：OCR 加固定位置 | <!--n:fix.all.silent-->0<!--/n--> 处 | <!--n:fix.all.per1000-->0<!--/n--> | <!--n:fix.all.right-->0%<!--/n--> | <!--n:fix.all.look-->0%<!--/n--> |
| *其中均匀抽出的 <!--n:llm.all.sheets-->24<!--/n--> 张，<!--n:llm.all.fields-->0<!--/n--> 个字段* | | | | |
| **本项目** | **<!--n:our.same.silent-->0<!--/n--> 处** | <!--n:our.same.per1000-->0<!--/n--> | <!--n:our.same.right-->0%<!--/n--> | <!--n:our.same.look-->0%<!--/n--> |
| 对照一：OCR 加固定位置 | <!--n:fix.same.silent-->0<!--/n--> 处 | <!--n:fix.same.per1000-->0<!--/n--> | <!--n:fix.same.right-->0%<!--/n--> | <!--n:fix.same.look-->0%<!--/n--> |
| 对照二：整张图交给本机大模型 | <!--n:llm.all.silent-->0<!--/n--> 处 | <!--n:llm.all.per1000-->0<!--/n--> | <!--n:llm.all.right-->0%<!--/n--> | <!--n:llm.all.look-->0%<!--/n--> |

对照二一张要 <!--n:llm.seconds-->0<!--/n--> 秒左右，所以只考了 <!--n:llm.all.sheets-->24<!--/n--> 张：六种拍照情况、见过和没见过的版式各占一样多，提问的先后事先排好。

**0 处不等于不会错。** 60 张一张都没中招，按统计只能说：同样难度的单子，中招的多半少于 <!--n:our.all.upper-->0%<!--/n-->。真实单子只会更难。

### 哪种照片最难（第二次考试的卷子）

不算整张拒读的 <!--n:our.all.refused-->0<!--/n--> 张，字段读对 <!--n:our.all.given_right-->0%<!--/n-->，要人看 <!--n:our.all.given_look-->0%<!--/n-->。分开看（拒读的算进去）：

| | 张数 | 悄悄读错 | 字段读对 | 要人看 |
|---|--:|--:|--:|--:|
| 见过的 5 种版式 | <!--n:our.seen.sheets-->0<!--/n--> | <!--n:our.seen.silent-->0<!--/n--> | <!--n:our.seen.right-->0%<!--/n--> | <!--n:our.seen.look-->0%<!--/n--> |
| 没见过的 2 种版式 | <!--n:our.new.sheets-->0<!--/n--> | <!--n:our.new.silent-->0<!--/n--> | <!--n:our.new.right-->0%<!--/n--> | <!--n:our.new.look-->0%<!--/n--> |
| 清楚 | <!--n:our.clear.sheets-->0<!--/n--> | <!--n:our.clear.silent-->0<!--/n--> | <!--n:our.clear.right-->0%<!--/n--> | <!--n:our.clear.look-->0%<!--/n--> |
| 歪斜 | <!--n:our.skew.sheets-->0<!--/n--> | <!--n:our.skew.silent-->0<!--/n--> | <!--n:our.skew.right-->0%<!--/n--> | <!--n:our.skew.look-->0%<!--/n--> |
| 模糊（其中 <!--n:our.blur.refused-->0<!--/n--> 张整张拒读，请人重拍） | <!--n:our.blur.sheets-->0<!--/n--> | <!--n:our.blur.silent-->0<!--/n--> | <!--n:our.blur.right-->0%<!--/n--> | <!--n:our.blur.look-->0%<!--/n--> |
| 阴影 | <!--n:our.shade.sheets-->0<!--/n--> | <!--n:our.shade.silent-->0<!--/n--> | <!--n:our.shade.right-->0%<!--/n--> | <!--n:our.shade.look-->0%<!--/n--> |
| 盖章遮挡 | <!--n:our.stamp.sheets-->0<!--/n--> | <!--n:our.stamp.silent-->0<!--/n--> | <!--n:our.stamp.right-->0%<!--/n--> | <!--n:our.stamp.look-->0%<!--/n--> |
| 手写改数 | <!--n:our.pen.sheets-->0<!--/n--> | <!--n:our.pen.silent-->0<!--/n--> | <!--n:our.pen.right-->0%<!--/n--> | <!--n:our.pen.look-->0%<!--/n--> |

### 拿掉一块会怎样

只说明每一块有没有用，不拿来挑方案。

| 做法 | 悄悄读错 | 字段读对 | 要人看 |
|---|--:|--:|--:|
| 完整做法 | <!--n:cut0.silent-->0<!--/n--> | <!--n:cut0.right-->0%<!--/n--> | <!--n:cut0.look-->0%<!--/n--> |
| 不读第二遍 | <!--n:cut1.silent-->0<!--/n--> | <!--n:cut1.right-->0%<!--/n--> | <!--n:cut1.look-->0%<!--/n--> |
| 不做算术核对 | <!--n:cut2.silent-->0<!--/n--> | <!--n:cut2.right-->0%<!--/n--> | <!--n:cut2.look-->0%<!--/n--> |
| 不看笔迹和印章 | <!--n:cut3.silent-->0<!--/n--> | <!--n:cut3.right-->0%<!--/n--> | <!--n:cut3.look-->0%<!--/n--> |
| 不放大小指数 | <!--n:cut4.silent-->0<!--/n--> | <!--n:cut4.right-->0%<!--/n--> | <!--n:cut4.look-->0%<!--/n--> |
| 不用大模型 | <!--n:cut5.silent-->0<!--/n--> | <!--n:cut5.right-->0%<!--/n--> | <!--n:cut5.look-->0%<!--/n--> |
| 检查全拿掉，只凭识别分低来提醒 | <!--n:cut6.silent-->0<!--/n--> | <!--n:cut6.right-->0%<!--/n--> | <!--n:cut6.look-->0%<!--/n--> |

## 靠什么不悄悄读错

- **先拉平。** 不找纸的边（影子一挡就找错），而是让同一行的字一样高、同一列的字对齐，反推出照片怎么歪的。
- **读三遍。** 原样、去掉影子和印章颜色、横向拉宽各读一遍，对不上就标出来。单位里的小指数（×10⁹/L 的 9）单独放大再读。
- **对账。** 血常规和生化里有些项目是互相算出来的：红细胞压积 = 红细胞 × 平均体积，总蛋白 = 白蛋白 + 球蛋白，五种白细胞的百分比加起来是 100。读错一个数，账就对不上。
- **对箭头。** 单子上自己印了 ↑↓，数值算出来的高低要和箭头一致。
- **看笔迹。** 有彩色墨水、有划线、有一位数字特别粗或特别高，就提醒。
- **该拒就拒。** 要人看的格子超过四成，一个数也不给，请人重拍。半对半错的表比没有更危险。试过把照片锐化再读，反而更差。
- **每张随机抽两处**"机器觉得没问题"的也让人看一眼。上线以后，靠这个数估计悄悄读错有多少。

大模型（qwen3.5:4b，本机运行）只管一件小事：规则认不出项目名时，让它在这一行的文字里认。考试卷里一共问了 <!--n:model.asked-->0<!--/n--> 行。它给的每个值都要能在原文里完整找到，而且一律标"要人看"。

## 做的时候踩到的几个坑

- **98 倒过来是 86。** 识别软件自带的方向判断会把"↓98"看成倒着的"86↑"，把握 0.99，低的变成了高的。改成整张图投票决定方向，不再逐行判断（`tests/test_ocr.py` 里能重现）。
- **箭头会变成 1。** 照片一糊，"21.3↓"就被读成"21.31"，读三遍都一样，把握 0.98。最后靠量间距分开：真的 1 挨着前一位，箭头前面有个空。
- **小数点一起丢，账还是平的。** 11.8 = 4.3 + 7.5 三个小数点全丢，118 = 43 + 75 照样对得上。所以另外规定：总带小数的项目读成整数，一定要人看。
- **表头换个词就不认得。** 第一次冻结之前自己另编了 5 种版式练手，才发现这个毛病，还发现没有表头时会悄悄丢行。两处都改了才冻结。
- **调试卷里没有的，考试才会考到。** 调试用的模糊照片多是没对准焦，考试卷里七张是手抖拍糊的，小数点整排消失，第一次就栽在这里。

## 写进医院系统

确认后的数据转成 HL7 FHIR R4（医院系统之间交换数据的国际格式）：一位病人、一份报告、每个项目一条结果。没有配服务器时存成文件，可以导出来看。

在本机起了一台真的 <!--n:hapi.server-->HAPI FHIR<!--/n--> 服务器（FHIR <!--n:hapi.version-->4.0.1<!--/n-->）测过，写进去的是考试卷 60 张单子的标准答案：

| 试了什么 | 结果 |
|---|---|
| 写 <!--n:hapi.sheets-->0<!--/n--> 张，马上读回来逐项核对 | 核对 <!--n:hapi.values-->0<!--/n--> 个值，<!--n:hapi.differences-->0<!--/n--> 张不一致 |
| 按 FHIR R4 的官方定义查 <!--n:hapi.checked-->0<!--/n--> 条 | <!--n:hapi.errors-->0<!--/n--> 个错误 |
| 同样的 60 张再写一遍 | 新增 <!--n:hapi.again-->0<!--/n--> 条，服务器认出是同一张单子 |
| 断网 | 说明连不上，单子留在本机，网好了再点一次 |
| 没有权限（在前面放了一个要口令的小程序来测） | 说明被拒绝，退回人工 |
| 已经写进去，但答复在路上丢了 | 再点一次，不会写成两份 |
| 同一张单子，数值不一样 | 不当作完成，退回人工核对 |

结果在 [results/hapi.json](results/hapi.json)。

## 个人信息

- 姓名、证件号、电话在文字里和图片上都默认遮住。看明文要写原因，每次都留记录。没找准姓名时，表格以外整块遮住。
- 考试卷上一共印了 <!--n:privacy.places_printed-->0<!--/n--> 处姓名、证件号、电话：图片上漏遮 <!--n:privacy.leaks_in_picture-->0<!--/n--> 处，默认显示的文字里漏 <!--n:privacy.leaks_in_shown_text-->0<!--/n--> 处，送给大模型的文字里漏 <!--n:privacy.leaks_sent_to_model-->0<!--/n--> 处。
- 数据只存本机的一个 SQLite 文件，可以按人删除，删完在磁盘文件里也找不到。这个文件本身没有加密，靠电脑的硬盘加密保护。
- 操作记录一条连着一条，改、删、插都查得出来。只删掉末尾几条要靠"每天抄一次末尾指纹"才能发现。

## 还不行的地方

- **没有真实单子的成绩。** 合成单子比真实的干净：没有折痕、没有反光、没有热敏纸褪色，手写只是字体模拟的。
- **黑笔直接在数字上描改**，专门考了 <!--n:over.numbers-->0<!--/n--> 个：<!--n:over.noticed-->0<!--/n--> 个有提醒，<!--n:over.quiet_wrong-->0<!--/n--> 个没提醒而且读错了。
- 两次考试的新版式是同一个本机模型写的用词，项目叫法大半相同，真正新的是列的先后、字体、人名和数值。
- 只认血常规和常见生化 56 个项目，只读数值结果；"阴性/阳性"这类文字结果、尿常规、影像和病理报告都不读。
- "不可能出现的数值"是假设的宽范围，项目编码没有经过检验科确认，上线前都要换成医院自己的。
- 没有请护士试用过，所以说不出能省多少时间。

## 在自己电脑上跑

要 Python 3.11。识别一张，在一台 4 核笔记本上一般 <!--n:time.wall_median-->0<!--/n--> 秒，慢的（最慢的二十分之一）要 <!--n:time.wall_p95-->0<!--/n--> 秒以上。

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt    # Windows；其他系统用 .venv/bin/python
.venv/Scripts/python start.py                              # 打开录入台，试用图片在 data/dev/img/
```

开着 [Ollama](https://ollama.com) 和 `qwen3.5:4b` 时会用大模型，没开也能用，规则认不出的行直接交给人。加 `--fhir http://127.0.0.1:18080/fhir` 就写进那台服务器。

```bash
.venv/Scripts/python run_all.py                    # 从存好的识别结果重算全部成绩，约 <!--n:time.rerun-->0<!--/n--> 分钟
.venv/Scripts/python -m pytest -q                  # 测试，约半分钟
.venv/Scripts/python scripts/mutation_check.py     # 故意改坏 <!--n:planted-->0<!--/n--> 处关键代码，抓到 <!--n:planted.caught-->0<!--/n--> 处
```

说明里的每个数都由程序从 `results/` 写进来，来自哪个文件哪个字段，在 [scripts/fill_docs.py](scripts/fill_docs.py) 里查得到。

## 文件在哪

| 位置 | 是什么 |
|---|---|
| `intake/` | 录入台：校正、识别、分列、检查、流程、接口、网页 |
| `synth/` | 画合成单子的程序 |
| `evaluate/` | 打分和两个对照 |
| `data/dev`、`data/exam1`、`data/exam2` | 调试卷、第一次和第二次考试卷，各 60 张，带标准答案 |
| `data/exam1_layouts`、`data/exam2_layouts` | 没见过的版式：另一个模型的原话，和人核对时改了什么 |
| `results/` | 全部结果，包括每张图识别出的原始文字 |
| [docs/design.md](docs/design.md) | 一页设计，动手前写的 |
| [docs/rollout.md](docs/rollout.md) | 落地说明：流程、谁做什么、问什么、怎么培训、什么时候停 |
| [docs/sources.md](docs/sources.md) | 数据、编码、标准从哪来，许可 |

## English summary

A small intake desk for paper lab reports brought in from other hospitals. A photo is straightened and read locally (RapidOCR), turned into a table by layout rules, and cross-checked: three readings, arithmetic between results, printed arrows, pen and stamp marks. The nurse only looks at the cells marked for review, a second person approves, and the result is written to a hospital system as HL7 FHIR R4 and read back for comparison. It compares numbers with the range printed on the sheet and gives no diagnosis.

On 60 unseen **synthetic** sheets (<!--n:our.all.fields-->0<!--/n--> fields, two layouts worded by another model after the code was frozen, scored once): <!--n:our.all.right-->0%<!--/n--> of fields right, <!--n:our.all.look-->0%<!--/n--> marked for review, <!--n:our.all.silent-->0<!--/n--> silent errors, against <!--n:fix.all.silent-->0<!--/n--> for fixed column positions. On an even 24-sheet sample a local vision model alone made <!--n:llm.all.silent-->0<!--/n-->, this project <!--n:our.same.silent-->0<!--/n-->. This was the second exam: the first one missed the pass line set in advance (<!--n:first.all.silent-->0<!--/n--> silent errors, mostly decimal points lost to camera shake) and its record is kept unchanged. Writing and reading back 60 sheets on a real HAPI FHIR server gave <!--n:hapi.differences-->0<!--/n--> differences.

Main limits: no real patient sheet was used, no hospital system was connected, and no nurse has tried it. Built by Wenjie Luo ([LUOaini1213](https://github.com/LUOaini1213)) with an AI coding assistant, December 2026. MIT licence.
