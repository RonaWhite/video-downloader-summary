# AI 学习总结的开源依赖

应用继续使用现有 yt-dlp、FFmpeg、FastAPI 和 React，其许可证见 README。

新增或复用的组件：

| 组件 | 许可与使用方式 |
|---|---|
| [WhisperX](https://github.com/m-bain/whisperX) 3.8.6 | BSD-2-Clause；隔离 Python 环境调用公开 alignment API，保留安装包许可 |
| [BiliNote](https://github.com/JefferyHcool/BiliNote) | MIT，Copyright (c) 2024 Jeffery Huang；移植 RequestChunker，改编笔记与合并提示词 |
| [pySBD](https://github.com/nipunsadvilkar/pySBD) 0.3.4 | MIT，中文/英文断句和字符跨度 |
| [pysubs2](https://github.com/tkarabela/pysubs2) 1.8.0 | MIT，平台时间字幕解析与字幕导出 |
| [Hugging Face transformers](https://github.com/huggingface/transformers) 4.57.6 | Apache-2.0；调用 ASR pipeline 的 `chunk_iter`、`rescale_stride`，使用重叠分块计算 CTC 声学输出后交给 WhisperX 对齐 |
| [Chinese wav2vec2 alignment model](https://huggingface.co/jonatasgrosman/wav2vec2-large-xlsr-53-chinese-zh-cn) | 模型卡 Apache-2.0；使用固定 revision，独立于 WhisperX 的代码许可 |
| [English wav2vec2 model](https://huggingface.co/facebook/wav2vec2-base-960h) | 模型卡 Apache-2.0；准备时保留 README 和 revision，不将模型许可误认为应用代码 |

BiliNote 来源提交为 `90940fde4d224d0f69ad99674f4af0a1ea52d3c4`。
原始路径为 `backend/app/gpt/request_chunker.py`、`backend/app/gpt/prompt.py`。
完整 MIT 文本保存在 [BiliNote-LICENSE.txt](backend/app/vendor/BiliNote-LICENSE.txt)。
分块实现保留上游代码，本应用提供消息构造、来源校验和费用预算；提示词适配为结构化笔记。

WhisperX 的安装依赖还包括 PyTorch、transformers、faster-whisper、pyannote-audio 等。
应用未启用说话人分离，也不下载其受限模型。分发安装环境或模型时须一并保留各自许可证。

平台字幕通过现有 yt-dlp 的公开字幕选项与提取器获取，不复制或修改上游字幕提取器。应用只增加轨道选择、结果校验、缓存和来源记录；B 站 JSON 时间字幕兼容读取复用原始条目时间，不另造识别或对齐算法。
