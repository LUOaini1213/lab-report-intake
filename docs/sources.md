# 数据、编码和依据从哪来

查看日期都是 2026-12-24。

## 单子

`data/dev`、`data/exam1`、`data/exam2`、`data/shake` 里的 225 张图全部由 `synth/` 里的程序画出来，是**合成**的。随机种子固定；数值按常见的血常规、生化情形编，互相能对上账（比如红细胞压积 = 红细胞 × 平均体积）。医院名带"虚构"，人名是"张样例"这一类，证件号的地区码是 000000，手机号以 100 开头，都不对应真实的人和机构。每张图下面印着"合成样张 仅供测试"。

画图用的是 Windows 和 Office 自带的字体，加上 Google Noto，只在本机渲染，字体文件没有放进仓。没有这些字体的电脑不能重画，但仓里已经带了画好的图和标准答案。

## 参考范围

用在两个地方：在合成单子上印一个像样的范围；让识别程序发现"单子上的范围读错了好几倍"（差三倍以上才提醒，多半是小数点丢了）。**结果高还是低，只和单子上印的范围比**，不用这张表。

要留意：画单子和查错用的是同一张表，这对本项目有利。为了看成绩是不是靠它，另外算了一遍不用这张表的成绩，几乎没变（README"拿掉一块会怎样"的最后一行）。

| 项目 | 依据 | 从哪里转引 |
|---|---|---|
| 血常规 18 项 | WS/T 405-2012《血细胞分析参考区间》 | [PMC11513302](https://europepmc.org/article/PMC/PMC11513302) 表 1、[PMC9542839](https://europepmc.org/article/PMC/PMC9542839) |
| 生化里的转氨酶、蛋白、电解质、肌酐等 | WS/T 404 系列《临床常用生化检验项目参考区间》 | [PMC7956001](https://europepmc.org/article/PMC/PMC7956001) 附表 1 |
| 其余（血脂、血糖、尿酸、血小板分布宽度等） | 没查到标准原文，**假设** | `synth/ref_ranges.json` 里逐项标了 |

两篇论文里男性血红蛋白的上限一篇写 175、一篇写 157，后者和其他来源不符，用 175。

## 不可能出现的数值

`intake/items.json` 里每个项目的上下限是**假设**，故意放得很宽，只用来拦明显读错的数（例如丢了小数点）。它不是参考范围，也不是危急值。上线前要换成检验科的数。

## 编码和数据格式

- **LOINC**（检验项目的国际编码）：57 个编码逐条在公开术语服务器 [tx.fhir.org](https://tx.fhir.org/r4) 查过名称和状态，结果在 `intake/loinc.json`（LOINC 2.83 版）。乳酸脱氢酶 2532-0 的状态是"不推荐"，因为它没写检测方法；单子上也没写方法，所以没有换成带方法的编码。
- **UCUM**（计量单位的国际写法）：<https://ucum.org/ucum>。
- **HL7 FHIR R4**：[Observation](https://hl7.org/fhir/R4/observation.html)、[DiagnosticReport](https://hl7.org/fhir/R4/diagnosticreport.html)、[Patient](https://hl7.org/fhir/R4/patient.html)。合成单子转出来的每条数据都带官方的“测试用健康数据”标记 `HTEST`（编码表 v3-ActReason，在 tx.fhir.org 查过）。
- 结构检查用 [fhir.resources](https://pypi.org/project/fhir.resources/) 8.4.0（BSD）；测试服务器用 [HAPI FHIR](https://hub.docker.com/r/hapiproject/hapi) v9.0.0-1（Apache 2.0）。

This material contains content from LOINC (http://loinc.org). LOINC is copyright © Regenstrief Institute, Inc. and the Logical Observation Identifiers Names and Codes (LOINC) Committee and is available at no cost under the license at http://loinc.org/license. LOINC® is a registered United States trademark of Regenstrief Institute, Inc.

## 识别和大模型

- 文字识别：[RapidOCR](https://github.com/RapidAI/RapidOCR)（rapidocr-onnxruntime 1.4.4，Apache 2.0），自带 PP-OCRv4 中文模型，本机运行。
- 本机大模型：[Ollama](https://ollama.com) 里的 `qwen3.5:4b`；考试卷里没见过的版式由 `gemma3:4b` 出题。

## 流程依据

[《医疗机构检查检验结果互认管理办法》](https://www.gov.cn/zhengce/zhengceku/2022-02/19/content_5674575.htm)（国卫医发〔2022〕6 号）：第十九条列了可以重新检查的情形，第二十一条要求不认外院结果时向病人说明。这里只引用，不作法律意见。
