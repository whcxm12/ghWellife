# 工程与交付流程

## 06　预检与产物

在干净的仓库根目录运行。Windows 用 PowerShell 7 和 npm.cmd，Linux 用 npm 及对应 Chromium 的系统依赖。建议 Node 24，预检支持 20.19+ 的 20 系列、22.13+ 的 22 系列及 24 以上，npm 9+。Python 3.10+ 开启断言。安装见[质量检查](quality.md)。浏览器必须真实启动，版本不匹配时安装匹配的 Chromium 或设置 CHROMIUM_PATH。平台限定测试及可选 SDK 的跳过单列，不能推算另一平台通过。

```sh
python -B scripts/preflight.py
python -B scripts/quality.py
git ls-files --eol frontend
```

前端源码与脚本使用 LF，检查锁文件 v3 和依赖声明，npm ci 再核对完整依赖。检查失败先核实 Git 差异，保留本地工作，不批量覆写。禁止拿旧报告代替本次输出。临时重建逐项比对文件集合与 SHA-256，检查结果见 data/quality/last.json。

确认暂存范围后用 `git write-tree` 得到根树。使用新的外部路径，下例将 TREE 替换成完整树号。正式验收和交付用提交号 COMMIT 再核对同一对归档。

```sh
python -B scripts/artifacts.py TREE ../qa.tar ../runtime.tar --create
python -B scripts/artifacts.py COMMIT ../qa.tar ../runtime.tar
```

记录源对象、根树、mywellife 子树、两包摘要及成员清单。验收包覆盖全部跟踪文件，运行包只含 mywellife/ 并保留前缀。用根树的对应条目核对路径、模式和 blob，包括缺件、重复与额外文件。只对可信本地产物操作，归档摘要还须与审批记录一致。将已验证的验收包解到空目录，再从该目录运行完整检查，保存本次报告和包摘要。单独运行质量命令无法证明文件来自指定提交。

## 07–08　接手与收尾

按[项目导航](agents/index.md)核对仓库和当前设计。按[工单规则](agents/triage-labels.md)保留审批、历史与证据。任何验收结论都要标明是开发自测、隔离验收还是生产复核。

## 09　敏感信息脱敏检查

每次提交前读取执行端 git-privacy 技能，使用可信外部脚本及私有策略。逐项检查实际暂存、文件名、完整说明、身份、附件及自定义词，保护本地钩子。外部复核只复用同一规则、位置、内容等共同绑定的 review_id。修改后重新扫描，工具异常或未决项立即阻断。可用以下命令重新调用扫描器取得计数摘要，参数 SCAN、POLICY、MESSAGE 分别为外部脚本、含 terms.json 和 reviews.json 的私有目录及说明文件。

```sh
python -B scripts/privacy_summary.py SCAN POLICY staged MESSAGE
python -B scripts/privacy_summary.py SCAN POLICY candidate COMMIT
python -B scripts/privacy_summary.py SCAN POLICY history COMMIT --exclude BASE
```

摘要只辅助定位工作量。仍须在可信环境直接执行技能命令并核实其原始结果、完整范围和人工项。提交后核对实际树、父级、身份与说明，推送前核实远端和所有新增提交、引用与标签。新分支不排除旧值。发布包与脱敏证据独立检查。保持原有发布授权和同步边界。

运行时用临时账户和合成账本验证。检查访问日志、错误响应、导入失败审计、历史接口、工作簿内部、回执和页面。预览应答及会话握手中的必要标识仅限对应流程使用。应用访问日志仅保留时间、方法、状态。反向代理与主机日志另行检查。默认不生成截图，若确需留存，用虚构输入，逐图检查可见内容、OCR、元数据和文件名。原始日志、截图和会话文件禁止自动归档。不能确认脱敏时阻断交付。

## 10　上线验证

统一入口内置回环演练。单独执行时将 PYTHONPATH 设为项目根，运行 `python -B test/browser/rehearse.py`。演练仅使用临时服务，不能出具生产通过结论。

每阶段先输出 running 再输出带非负整数耗时的 passed，依次为 startup、business、layout，末行只能有一份成功汇总。失败、重复、乱序、未知或不完整事件均不通过。历史记录检查按 1440、390、320 三档宽度，清空与恢复截止日两个方向，继续填写、放弃修改和未修改返回三种操作逐条完成断言后计数。18 个组合各须出现一次。

|阶段|检查及证据|失败后处理|
|---|---|---|
|startup|登录 HTML、响应头、8 个匿名拒绝、3 个资源摘要、三种宽度登录页和登录接口|先查版本、服务、网络和授权，禁止反复登录|
|business|首页、导航和旧书签、三宽度双向历史返回 18 条，阻止非同源与写请求|检查主路径、返回定位及错误，禁止重放业务写入|
|layout|复用桌面股票页，其余页面直接进入，等待内容与字体就绪，12 页四宽度共 48 项，检查 HTTP 与脚本异常|核实页面标记、资源、布局和稳定性|

阶段开始和结束输出受控事件，耗时用毫秒。先看首个失败阶段及原因。总超时中断时用最后一个 running 定位。只在确认已恢复、原因查明和重新获准后重试。顺序执行，遇错停止，不增加超时，不自动重放。

正式接入须新建绑定候选的私有计划，沿用原执行器对审批、目标、脚本、包、清单、会话助手和备份的校验。禁止直接复用历史计划。激活后立即调用 scripts/release_check.py 的 after_activation。传入的 browser 回调须用独立子进程和给定的 240 秒硬时限执行 verify_browser，非零退出或缺证抛错，验明成功后返回 True。传入已校验的只读运行目录、HTTPS 基址及私有登录回调。保持 TLS、目标与主机密钥验证。postflight 回调须核实候选、进程、服务、备份、账本完整性、主数据和配置摘要，全部符合才返回 True。任何阶段失败都必须执行原 rollback 并复核恢复结果。切换后还需按原计划核查服务稳定、重启计数、版本指针及公开入口。回环演练不涉及这些生产操作。
