# 外院检验单录入台

病人带来外院的纸质检验单，拍一张照片，程序在本机把它读成表格，护士只对着原图看没把握的几处，第二个人复核后才写进系统。
在 60 张没见过的**合成**单子上，字段读对 <!--n:our.all.right-->94.3%<!--/n-->，要人看的占 <!--n:our.all.look-->9.6%<!--/n-->；读错了却没提醒的有 <!--n:our.all.silent-->0<!--/n--> 处（一共 <!--n:our.all.fields-->5,688<!--/n--> 个字段），同样的考题，用"先认字、再按固定位置取数"这种常见做法有 <!--n:fix.all.silent-->23<!--/n--> 处。这是第二次考试的成绩，第一次有 <!--n:first.all.silent-->22<!--/n--> 处，没及格。
最大的局限：单子全是程序画的，没有用过真实病人的单子，也没接过任何医院的系统。真实单子更杂，上线前必须先和手工录入并行试一段时间。

**不提供诊断。** 程序只把结果和单子上印的参考范围比高低。

![核对台：左边原图，右边表格，黄色是要人看的](docs/img/desk.png)

**想直接点一点：** 打开[演示网页](https://luoaini1213.github.io/lab-report-intake/)，或者下载 [docs/demo.html](docs/demo.html) 双击打开，不用装任何东西（单子和人都是虚构的，识别结果是录好的，页面上写明了）。[40 秒录像](docs/demo.mp4)是真程序跑的，写进的是本机的测试服务器，等识别的十来秒剪掉了。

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
| 第一版 | 第一次考试，60 张 | <!--n:first.all.silent-->22<!--/n--> 处 | <!--n:first.all.per1000-->3.9<!--/n--> | <!--n:first.all.right-->93.5%<!--/n--> | <!--n:first.all.look-->13.8%<!--/n--> | <!--n:first.all.refused-->1<!--/n--> 张 |
| **改后** | **第二次考试，另出的 60 张** | <!--n:our.all.silent-->0<!--/n--> 处 | <!--n:our.all.per1000-->0.0<!--/n--> | <!--n:our.all.right-->94.3%<!--/n--> | <!--n:our.all.look-->9.6%<!--/n--> | <!--n:our.all.refused-->3<!--/n--> 张 |
| 第一版 | 同上 | <!--n:old2.all.silent-->1<!--/n--> 处 | <!--n:old2.all.per1000-->0.2<!--/n--> | <!--n:old2.all.right-->94.8%<!--/n--> | <!--n:old2.all.look-->9.1%<!--/n--> | <!--n:old2.all.refused-->2<!--/n--> 张 |
| **改后** | **加考，另出的 45 张，全是手抖拍糊的** | <!--n:shake.all.silent-->0<!--/n--> 处 | <!--n:shake.all.per1000-->0.0<!--/n--> | <!--n:shake.all.right-->11.9%<!--/n--> | <!--n:shake.all.look-->90.4%<!--/n--> | <!--n:shake.all.refused-->39<!--/n--> 张 |
| 第一版 | 同上 | <!--n:oldshake.all.silent-->52<!--/n--> 处 | <!--n:oldshake.all.per1000-->12.3<!--/n--> | <!--n:oldshake.all.right-->39.9%<!--/n--> | <!--n:oldshake.all.look-->74.4%<!--/n--> | <!--n:oldshake.all.refused-->22<!--/n--> 张 |

- **第一回没及格。** <!--n:first.all.silent-->22<!--/n--> 处里有 <!--n:first.blur.silent-->21<!--/n--> 处出在模糊照片上：手抖把小数点抹掉了，"137.0-147.0"读成"1370-1470"。另外有 <!--n:first.leaks-->22<!--/n--> 张图上的"医保号"没遮住，因为词表里没有这个字头。照着改完，重新冻结，另出新卷。
- **第二回及格，但不全是改得好。** 把第一版拿来做这份新卷，也只悄悄读错 <!--n:old2.all.silent-->1<!--/n--> 处：这份卷子碰巧容易一些。所以又加考了一份专门为难它的。
- **加考才看出改动有没有用。** 手抖的照片，第一版悄悄读错 <!--n:oldshake.all.silent-->52<!--/n--> 处，改后 <!--n:shake.all.silent-->0<!--/n--> 处。代价也很清楚：<!--n:shake.all.sheets-->45<!--/n--> 张里拒读 <!--n:shake.all.refused-->39<!--/n--> 张，请人重拍；要人看的占 <!--n:shake.all.look-->90.4%<!--/n-->，远远超过平时三成的线。手抖成这样的照片，现在是不收，不是读得好。
- **改后的程序再做第一份卷子**（已经看过，只能参考）：悄悄读错 <!--n:after.all.silent-->0<!--/n--> 处，代价同样是拒读，从 <!--n:first.all.refused-->1<!--/n--> 张变成 <!--n:after.all.refused-->8<!--/n--> 张，字段读对从 <!--n:first.all.right-->93.5%<!--/n--> 降到 <!--n:after.all.right-->86.0%<!--/n-->。
- "要人看"的比例里没有算两样：每张另外随机抽查的两处，和姓名、号码这些病人信息（下面单独说）。
- 整张拒读的单子，全部字段都算没读对、都算要人看。每回的原始记录都在 [results](results) 里，第一回的原样留在 [results/first_exam](results/first_exam)。

### 和别的做法比（第二次考试的卷子）

| | 悄悄读错 | 每千个字段 | 字段读对 | 要人看 |
|---|--:|--:|--:|--:|
| *考试卷全部 <!--n:our.all.sheets-->60<!--/n--> 张，<!--n:our.all.fields-->5,688<!--/n--> 个字段* | | | | |
| **本项目** | **<!--n:our.all.silent-->0<!--/n--> 处** | <!--n:our.all.per1000-->0.0<!--/n--> | <!--n:our.all.right-->94.3%<!--/n--> | <!--n:our.all.look-->9.6%<!--/n--> |
| 对照一：认出字，再按固定位置取数 | <!--n:fix.all.silent-->23<!--/n--> 处 | <!--n:fix.all.per1000-->4.0<!--/n--> | <!--n:fix.all.right-->57.9%<!--/n--> | <!--n:fix.all.look-->44.6%<!--/n--> |
| *其中均匀抽出的 <!--n:llm.all.sheets-->24<!--/n--> 张，<!--n:llm.all.fields-->2,400<!--/n--> 个字段* | | | | |
| **本项目** | **<!--n:our.same.silent-->0<!--/n--> 处** | <!--n:our.same.per1000-->0.0<!--/n--> | <!--n:our.same.right-->99.7%<!--/n--> | <!--n:our.same.look-->3.5%<!--/n--> |
| 对照一：认出字，再按固定位置取数 | <!--n:fix.same.silent-->8<!--/n--> 处 | <!--n:fix.same.per1000-->3.3<!--/n--> | <!--n:fix.same.right-->58.8%<!--/n--> | <!--n:fix.same.look-->42.8%<!--/n--> |
| 对照二：整张图交给本机大模型 | <!--n:llm.all.silent-->52<!--/n--> 处 | <!--n:llm.all.per1000-->21.7<!--/n--> | <!--n:llm.all.right-->96.1%<!--/n--> | <!--n:llm.all.look-->1.8%<!--/n--> |

对照二一张要 <!--n:llm.seconds-->142<!--/n--> 秒左右，所以只考了 <!--n:llm.all.sheets-->24<!--/n--> 张：六种拍照情况、见过和没见过的版式各占一样多，提问的先后事先排好。

**固定位置的做法输在哪。** 见过的 5 种版式事先量好了每一列在哪，它读对 <!--n:fix.seen.right-->91.6%<!--/n-->，和本项目的 <!--n:our.seen.right-->93.6%<!--/n--> 差不多；没见过的版式没有量过，只能拿最常见的一种去套，读对只有 <!--n:fix.new.right-->12.2%<!--/n-->，总数是这样拉下来的。它悄悄读错的 <!--n:fix.all.silent-->23<!--/n--> 处里，<!--n:fix.refused.silent-->15<!--/n--> 处出在本项目整张拒读的 <!--n:our.all.refused-->3<!--/n--> 张模糊照片上；其余 <!--n:our.all.given-->57<!--/n--> 张，它有 <!--n:fix.given.silent-->8<!--/n--> 处，本项目 0 处。

**大模型自己看图，读得其实很准，但出错时一声不吭。** <!--n:llm.all.silent-->52<!--/n--> 处里有 <!--n:llm.all.lost_fields-->48<!--/n--> 处出在同一张双栏的单子上：它把左半边 <!--n:llm.all.lost_rows-->12<!--/n--> 行整个漏掉了；另外 <!--n:llm.pen.silent-->4<!--/n--> 处是手写改过的数，它抄的是改之前的那个。都没有提醒。它也不说每个数在图上哪里，人没法对着图核。所以没让它当主力。下一步可以拿它当第二双眼睛：两边读得不一样，就提醒。

**0 处不等于不会错。** 60 张一张都没中招，按统计只能说：同样难度的单子，中招的多半少于 <!--n:our.all.upper-->5%<!--/n-->。真实单子只会更难。

### 哪种照片最难（第二次考试的卷子）

不算整张拒读的 <!--n:our.all.refused-->3<!--/n--> 张，字段读对 <!--n:our.all.given_right-->99.4%<!--/n-->，要人看 <!--n:our.all.given_look-->4.7%<!--/n-->。分开看（拒读的算进去）：

| | 张数 | 悄悄读错 | 字段读对 | 要人看 |
|---|--:|--:|--:|--:|
| 见过的 5 种版式 | <!--n:our.seen.sheets-->36<!--/n--> | <!--n:our.seen.silent-->0<!--/n--> | <!--n:our.seen.right-->93.6%<!--/n--> | <!--n:our.seen.look-->10.7%<!--/n--> |
| 没见过的 2 种版式 | <!--n:our.new.sheets-->24<!--/n--> | <!--n:our.new.silent-->0<!--/n--> | <!--n:our.new.right-->95.2%<!--/n--> | <!--n:our.new.look-->8.1%<!--/n--> |
| 清楚 | <!--n:our.clear.sheets-->10<!--/n--> | <!--n:our.clear.silent-->0<!--/n--> | <!--n:our.clear.right-->99.9%<!--/n--> | <!--n:our.clear.look-->3.0%<!--/n--> |
| 歪斜 | <!--n:our.skew.sheets-->10<!--/n--> | <!--n:our.skew.silent-->0<!--/n--> | <!--n:our.skew.right-->100.0%<!--/n--> | <!--n:our.skew.look-->1.6%<!--/n--> |
| 模糊（其中 <!--n:our.blur.refused-->3<!--/n--> 张整张拒读，请人重拍） | <!--n:our.blur.sheets-->10<!--/n--> | <!--n:our.blur.silent-->0<!--/n--> | <!--n:our.blur.right-->66.8%<!--/n--> | <!--n:our.blur.look-->41.7%<!--/n--> |
| 阴影 | <!--n:our.shade.sheets-->10<!--/n--> | <!--n:our.shade.silent-->0<!--/n--> | <!--n:our.shade.right-->100.0%<!--/n--> | <!--n:our.shade.look-->1.4%<!--/n--> |
| 盖章遮挡 | <!--n:our.stamp.sheets-->10<!--/n--> | <!--n:our.stamp.silent-->0<!--/n--> | <!--n:our.stamp.right-->99.9%<!--/n--> | <!--n:our.stamp.look-->5.7%<!--/n--> |
| 手写改数 | <!--n:our.pen.sheets-->10<!--/n--> | <!--n:our.pen.silent-->0<!--/n--> | <!--n:our.pen.right-->98.9%<!--/n--> | <!--n:our.pen.look-->4.6%<!--/n--> |

手写改数的 <!--n:our.pen.sheets-->10<!--/n--> 张里，真正改过的只有 <!--n:handwritten-->14<!--/n--> 个数，样本很小；黑笔直接描改另外专门考了一次，见"还不行的地方"。

### 拿掉一块会怎样

只说明每一块有没有用，不拿来挑方案。

| 做法 | 第二次考试，悄悄读错 | 字段读对 | 要人看 | 加考（手抖），悄悄读错 |
|---|--:|--:|--:|--:|
| 完整做法 | <!--n:cut0.silent-->0<!--/n--> | <!--n:cut0.right-->94.3%<!--/n--> | <!--n:cut0.look-->9.6%<!--/n--> | <!--n:cutshake0.silent-->0<!--/n--> |
| 不读第二遍 | <!--n:cut1.silent-->0<!--/n--> | <!--n:cut1.right-->94.3%<!--/n--> | <!--n:cut1.look-->9.6%<!--/n--> | <!--n:cutshake1.silent-->0<!--/n--> |
| 不做算术核对 | <!--n:cut2.silent-->0<!--/n--> | <!--n:cut2.right-->94.3%<!--/n--> | <!--n:cut2.look-->9.5%<!--/n--> | <!--n:cutshake2.silent-->0<!--/n--> |
| 不看笔迹和印章 | <!--n:cut3.silent-->1<!--/n--> | <!--n:cut3.right-->94.3%<!--/n--> | <!--n:cut3.look-->9.1%<!--/n--> | <!--n:cutshake3.silent-->0<!--/n--> |
| 不放大小指数 | <!--n:cut4.silent-->0<!--/n--> | <!--n:cut4.right-->93.3%<!--/n--> | <!--n:cut4.look-->11.3%<!--/n--> | <!--n:cutshake4.silent-->0<!--/n--> |
| 不用大模型 | <!--n:cut5.silent-->0<!--/n--> | <!--n:cut5.right-->94.2%<!--/n--> | <!--n:cut5.look-->9.7%<!--/n--> | <!--n:cutshake5.silent-->0<!--/n--> |
| 检查全拿掉，只凭识别分低来提醒 | <!--n:cut6.silent-->5<!--/n--> | <!--n:cut6.right-->93.2%<!--/n--> | <!--n:cut6.look-->8.5%<!--/n--> | <!--n:cutshake6.silent-->22<!--/n--> |
| 一张都不拒读，再糊也给数 | <!--n:cut7.silent-->5<!--/n--> | <!--n:cut7.right-->95.7%<!--/n--> | <!--n:cut7.look-->9.2%<!--/n--> | <!--n:cutshake7.silent-->160<!--/n--> |
| 不用"常见范围表" | <!--n:cut8.silent-->0<!--/n--> | <!--n:cut8.right-->94.3%<!--/n--> | <!--n:cut8.look-->9.5%<!--/n--> | <!--n:cutshake8.silent-->1<!--/n--> |

**最要紧的一块是拒读。** 糊的照片如果一张都不拒，悄悄读错就回来了，手抖的那份尤其多；也就是说，0 处有一部分是靠"不收"换来的，不全是读得准。但检查本身也管用：拒读线不变，还用第一版的，改后的程序在加考里悄悄读错 <!--n:cutshake9.silent-->6<!--/n--> 处，第一版是 <!--n:oldshake.all.silent-->52<!--/n--> 处。其余的检查只拿掉一种，多半看不出差别，因为它们互相补位。画单子和查错用的是同一张"常见范围表"，拿掉它，成绩几乎不变，说明成绩不是靠它。大模型的用处很小：它只多认出几个项目名。

## 靠什么不悄悄读错

- **先拉平。** 不找纸的边（影子一挡就找错），而是让同一行的字一样高、同一列的字对齐，反推出照片怎么歪的。
- **读三遍。** 原样、去掉影子和印章颜色、横向拉宽各读一遍，对不上就标出来。单位里的小指数（×10⁹/L 的 9）单独放大再读。
- **对账。** 血常规和生化里有些项目是互相算出来的：红细胞压积 = 红细胞 × 平均体积，总蛋白 = 白蛋白 + 球蛋白，五种白细胞的百分比加起来是 100。读错一个数，账就对不上。
- **对箭头。** 单子上自己印了 ↑↓，数值算出来的高低要和箭头一致。
- **看笔迹。** 有彩色墨水、有划线、有一位数字特别粗或特别高，就提醒。
- **该拒就拒。** 要人看的格子超过四成，一个数也不给，请人重拍。半对半错的表比没有更危险。
- **每张随机抽两处**"机器觉得没问题"的也让人看一眼。上线以后，靠这个数估计悄悄读错有多少。

大模型（qwen3.5:4b，本机运行）只管一件小事：规则认不出项目名时，让它在这一行的文字里认。考试卷里一共问了 <!--n:model.asked-->28<!--/n--> 行。它给的每个值都要能在原文里完整找到，而且一律标"要人看"。

## 做的时候踩到的几个坑

- **98 倒过来是 86。** 识别软件自带的方向判断会把"↓98"看成倒着的"86↑"，把握 0.99，低的变成了高的。改成整张图投票决定方向，不再逐行判断（`tests/test_ocr.py` 里能重现）。
- **箭头会变成 1。** 照片一糊，"21.3↓"就被读成"21.31"，读三遍都一样，把握 0.98（`results/ocr/dev/dev_023.json`）。最后靠量间距分开：真的 1 挨着前一位，箭头前面有个空。
- **小数点一起丢，账还是平的。** 11.8 = 4.3 + 7.5 三个小数点全丢，118 = 43 + 75 照样对得上。所以另外规定：总带小数的项目读成整数，一定要人看。
- **表头换个词就不认得。** 第一次冻结之前自己另编了 5 种版式练手，才发现这个毛病，还发现没有表头时会悄悄丢行。两处都改了才冻结。
- **调试卷里没有的，考试才会考到。** 调试用的 10 张模糊照片，6 张是图太小，4 张是没对准焦，一张手抖的都没有；第一次考试有 7 张手抖的，小数点整排消失，就栽在这里。

## 写进医院系统

确认后的数据转成 HL7 FHIR R4（医院系统之间交换数据的国际格式）：一位病人、一份报告、每个项目一条结果。没有配服务器时存成文件，可以导出来看。

在本机起了一台真的 FHIR 服务器（开源的 <!--n:hapi.server-->HAPI FHIR Server 9.0.0<!--/n-->，FHIR <!--n:hapi.version-->4.0.1<!--/n-->）测过，写进去的是考试卷 60 张单子的标准答案：

| 试了什么 | 结果 |
|---|---|
| 写 <!--n:hapi.sheets-->60<!--/n--> 张，马上读回来逐项核对 | 每条结果核对 10 样（编码、名称、大于小于号、数值、单位、上限、下限、高低、两个时间），每位病人 3 样，一共 <!--n:hapi.values-->14,100<!--/n--> 个值，<!--n:hapi.differences-->0<!--/n--> 处不一致 |
| 让服务器按 FHIR R4 的官方定义检查，查了前 4 张单子的 <!--n:hapi.checked-->102<!--/n--> 条 | <!--n:hapi.errors-->0<!--/n--> 个错误；另有 <!--n:hapi.warnings-->300<!--/n--> 条提醒，不影响写入：缺一段给人看的文字说明、单条检查时去掉了指向病人的引用、服务器里没装检验编码表 |
| 同样的 60 张再写一遍 | 新增 <!--n:hapi.again-->0<!--/n--> 条，服务器认出是同一张单子 |
| 断网 | 说明连不上，单子留在本机，网好了再点一次 |
| 没有权限（在前面放了一个要口令的小程序来测） | 说明被拒绝，退回人工 |
| 已经写进去，但答复在路上丢了 | 再点一次，不会写成两份 |
| 同一张单子，数值不一样 | 不当作完成，退回人工核对 |

结果在 [results/hapi.json](results/hapi.json)。

## 个人信息

- 姓名、证件号、电话在文字里和图片上都默认遮住。看明文要写原因，每次都留记录。没找准姓名时，表格以外整块遮住。
- 第二次考试的卷子上一共印了 <!--n:privacy.places_printed-->200<!--/n--> 处姓名、证件号、电话：图片上漏遮 <!--n:privacy.leaks_in_picture-->1<!--/n--> 处（一张模糊照片上，条码旁边很小的姓名没被认出来），默认显示的文字里漏 <!--n:privacy.leaks_in_shown_text-->0<!--/n--> 处，送给大模型的文字里漏 <!--n:privacy.leaks_sent_to_model-->0<!--/n--> 处。
- 姓名和号码本身读得对不对，另外算：第二次考试里读对的，姓名 <!--n:patient.name-->57/60<!--/n-->、证件号 <!--n:patient.id-->59/60<!--/n-->、电话 <!--n:patient.phone-->52/53<!--/n-->，没读对的都有提醒。加考里有 <!--n:patientshake.quiet-->10<!--/n--> 处没读对也没提醒，都在整张拒读的单子上；这种单子录入台什么都不给，所以没有流到人手里。
- 数据只存在本机的一个数据库文件（SQLite）里，可以按人删除，删完在这个文件里也找不到。文件本身没有加密，靠电脑的硬盘加密保护。
- 操作记录一条连着一条，改、删、插都查得出来。只删掉末尾几条要靠"每天抄一次末尾指纹"才能发现。

## 还不行的地方

- **没有真实单子的成绩。** 合成单子比真实的干净：没有折痕、没有反光、没有热敏纸褪色，手写只是字体模拟的。
- **黑笔直接在数字上描改**，专门考了 <!--n:over.numbers-->900<!--/n--> 个：<!--n:over.noticed-->842<!--/n--> 个有提醒，<!--n:over.quiet_wrong-->23<!--/n--> 个没提醒而且读错了。没动过的 <!--n:over.left-->500<!--/n--> 个里，误报 <!--n:over.false-->42<!--/n--> 个。
- 两次考试的新版式是同一个本机模型写的用词，项目叫法大半相同，真正新的是列的先后、字体、人名和数值。
- 三种角色现在点一下就能换，没有密码。真要用，得接医院自己的登录。
- 只认血常规和常见生化 56 个项目，只读数值结果；"阴性/阳性"这类文字结果、尿常规、影像和病理报告都不读。
- "不可能出现的数值"是假设的宽范围，项目编码没有经过检验科确认，上线前都要换成医院自己的。
- 没有请护士试用过，所以说不出能省多少时间。

## 在自己电脑上跑

要 Python 3.11。识别一张，在一台 4 核笔记本上一般 <!--n:time.wall_median-->10<!--/n--> 秒，慢的（最慢的二十分之一）要 <!--n:time.wall_p95-->26<!--/n--> 秒以上。

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt    # Windows；其他系统用 .venv/bin/python
.venv/Scripts/python start.py                              # 打开录入台，试用图片在 data/dev/img/
```

开着 [Ollama](https://ollama.com)（在本机跑大模型的工具）和 `qwen3.5:4b` 时会用大模型，没开也能用，规则认不出的行直接交给人。加 `--fhir http://127.0.0.1:18080/fhir` 就写进那台服务器。

```bash
.venv/Scripts/python run_all.py                    # 从存好的识别结果重算全部成绩，约 <!--n:time.rerun-->2<!--/n--> 分钟
.venv/Scripts/python -m pytest -q                  # 测试，约半分钟
.venv/Scripts/python scripts/mutation_check.py     # 故意改坏 <!--n:planted-->67<!--/n--> 处关键代码，抓到 <!--n:planted.caught-->67<!--/n--> 处
```

说明里的成绩都由程序从 `results/` 写进来，来自哪个文件哪个字段，在 [scripts/fill_docs.py](scripts/fill_docs.py) 里查得到。

## 文件在哪

| 位置 | 是什么 |
|---|---|
| `intake/` | 录入台：校正、识别、分列、检查、流程、接口、网页 |
| `synth/` | 画合成单子的程序 |
| `evaluate/` | 打分和两个对照 |
| `data/dev`、`data/exam1`、`data/exam2`、`data/shake` | 调试卷、第一次考试、第二次考试各 60 张，加考 45 张，都带标准答案 |
| `data/exam1_layouts`、`data/exam2_layouts` | 没见过的版式：另一个模型的原话，和 AI 助手核对时改了什么 |
| `results/` | 全部结果，包括每张图识别出的原始文字 |
| [docs/design.md](docs/design.md) | 一页设计，动手前写的 |
| [docs/rollout.md](docs/rollout.md) | 落地说明：流程、谁做什么、问什么、怎么培训、什么时候停 |
| [docs/sources.md](docs/sources.md) | 数据、编码、标准从哪来，许可 |

## English summary

A small intake desk for paper lab reports brought in from other hospitals. A photo is straightened and read locally (RapidOCR), turned into a table by layout rules, and cross-checked: three readings, arithmetic between results, printed arrows, pen and stamp marks. The nurse only looks at the cells marked for review, a second person approves, and the result is written to an HL7 FHIR R4 server (the format hospital systems exchange) and read back for comparison. It compares numbers with the range printed on the sheet and gives no diagnosis.

On 60 unseen **synthetic** sheets (<!--n:our.all.fields-->5,688<!--/n--> fields, two layouts worded by another model after the code was frozen, scored once): <!--n:our.all.right-->94.3%<!--/n--> of fields right, <!--n:our.all.look-->9.6%<!--/n--> marked for review, <!--n:our.all.silent-->0<!--/n--> silent errors, against <!--n:fix.all.silent-->23<!--/n--> for fixed column positions (<!--n:fix.refused.silent-->15<!--/n--> of them on the <!--n:our.all.refused-->3<!--/n--> blurred sheets this project refused to read). On an even <!--n:llm.all.sheets-->24<!--/n-->-sheet sample a local vision model alone made <!--n:llm.all.silent-->52<!--/n--> (<!--n:llm.all.lost_fields-->48<!--/n--> of them on one sheet where it skipped half the table), this project <!--n:our.same.silent-->0<!--/n-->. This was the second exam. The first one missed the pass line set in advance (<!--n:first.all.silent-->22<!--/n--> silent errors, mostly decimal points lost to camera shake). The second paper happened to be easier, so the same version also sat an extra paper of <!--n:shake.all.sheets-->45<!--/n--> shaken photos: the first version made <!--n:oldshake.all.silent-->52<!--/n--> silent errors there, the current one <!--n:shake.all.silent-->0<!--/n-->, at the price of refusing <!--n:shake.all.refused-->39<!--/n--> of them. Writing and reading back 60 sheets on a real HAPI FHIR server gave <!--n:hapi.differences-->0<!--/n--> differences.

Main limits: no real patient sheet was used, no hospital system was connected, and no nurse has tried it. Built by Wenjie Luo ([LUOaini1213](https://github.com/LUOaini1213)) with an AI coding assistant, December 2026. MIT licence.
