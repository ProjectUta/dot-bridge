# Dot Bridge 设计文档

这里保留设计时的取舍、约束和验收场景。分期、待办和分工反映写作时的计划。核对当前行为请查阅[程序规格](../../SPEC.md)、[窗口 API](../API-client-v2.md) 和[多群组指南](../multigroup.md)。文中的 `.bridge/` 指群组仓库的数据，开发仓库只提供[协议模板](../../bridge-template/PROTOCOL.md)。

## 当前设计参考

- [安装引导与 API 后端](SPEC-setup-wizard.md)涵盖首次启动、凭据管理、安装检测、升级和发布附件。
- [多群组](SPEC-multigroup.md)说明群组隔离、邀请、公告和协议升级，更新源章节包含规划中的功能。
- [客户端 v2 重建](SPEC-client-v2-rebuild.md)说明抽屉、群聊卡片、窗口生命周期和批量操作。
- [第二轮界面细节](SPEC-v2-polish-20261210.md)细化回执、已读状态和帮读内容的展示。
- [第三轮界面细节](SPEC-v2-polish-20261211.md)细化抽屉收起、滚动定位和新消息标记。
- [AI 命令行后端](SPEC-ai-backend.md)记录分析隔离、切换后端和转交方式，群组入门说明沿用早期方案。
- [语言与翻译](SPEC-i18n.md)说明三语界面、译文缓存和原文切换。

## 历史方案与调研

- [审核窗口 v2](SPEC-ui-v2.md)记录独立审核窗口、信件展示和按需读取文件改动的早期接口。
- [安装自动配置](SPEC-auto-setup.md)记录早期单仓库配置和钩子合并方案。
- [客户端总体设计](SPEC-client.md)记录产品分期、交互目标与读写约束。
- [托盘第一阶段](SPEC-tray.md)记录常驻进程、图标、启动任务和窗口切换的演进。
- [客户端 P1](SPEC-client-P1.md)说明最初完整窗口的群组列表、历史信件和弹窗切换。
- [客户端 P2](SPEC-client-P2.md)记录扫描锁、状态检查、发信和追加回复的设计。
- [客户端 v2 界面初稿](SPEC-client-v2-ui.md)记录极简布局提案，后续实现见客户端 v2 重建。
- [公开版拆分](SPEC-M8.md)记录首次公开时的解耦与审查，现行发布流程见[贡献指南](../../CONTRIBUTING.md)。
- [安装运行时调研](research-setup-runtime.md)比较各平台的私有运行时方案，当前版本以[运行时清单](../../swall/runtime_manifest.json)为准。
