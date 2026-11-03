# CMM 健康档案：ADP 接入版 Streamlit

本程序连接你已在腾讯云 ADP 中跑通的 `cmm_streamlit_v1` 工作流，提供居民/管理员登录、档案操作、动态筛查表单、预测报告、归档状态、报告下载和报告追问。

`session_token` 和 `record_ticket` 由页面自动保存并随请求传入，无需手动复制 JSON。32 项筛查字段由你的档案服务实时返回，页面不固定指南 ID 或模型预测值。

## 一、在 ADP 发布工作流

1. 打开你的 ADP 应用，确认使用“单工作流模式”，绑定已经调试成功的 CMM 工作流。
2. 保存最新配置，包括你刚替换的请求解析代码、迁入后的知识库和标签配置。
3. 启用工作流并发布应用。控制台调试成功后，仍需发布，外部 API 才能调用对应版本。
4. 在已发布应用的“应用发布 → 服务状态”或应用列表中的“调用”入口打开调用信息，复制该应用的 AppKey。

此版本只需要配置 **ADP 应用自己的 AppKey**。配置项名为 `ADP_APP_KEY`。它与登录结果中的 session_token、本次表单的 record_ticket 是不同的值。

官方接口：[ADP 新版 HTTP SSE 接口](https://cloud.tencent.com/document/product/1759/129202)。本程序使用 `https://wss.lke.cloud.tencent.com/adp/v2/chat`，支持 text.delta、text.replace、message.done 和 response.completed。

## 二、先在 Windows 本地运行

1. 解压 `CMM_Streamlit_ADP.zip`。进入解压后的目录，确认能直接看到 `streamlit_app.py`、`adp_client.py`、`requirements.txt` 和 `start_local.bat`。
2. 双击 `start_local.bat`。首次运行会创建 `.streamlit/secrets.toml`，并通过记事本打开它。
3. 将文件中的占位文字替换为 ADP 的真实 AppKey，保留双引号：

   ```toml
   ADP_APP_KEY = "这里填你已发布ADP应用的真实AppKey"
   ```

4. 在记事本中保存并关闭，再次双击 `start_local.bat`。脚本会在当前目录创建 `.venv` 虚拟环境、安装依赖并启动 Streamlit。
5. 在浏览器打开终端显示的 Local URL，通常是 `http://localhost:8501`。本地测试期间保持启动窗口运行。

本机需要安装 Python，推荐 Python 3.12。如果启动脚本提示找不到 python，请从 [Python 官网](https://www.python.org/downloads/)安装并将 Python 加入 PATH，再重新打开终端。

如果你使用本次交付在当前电脑中已保存的源码目录，也可以在 PowerShell 手动执行：

```powershell
cd "C:\Users\jmm20\Documents\Codex\2026-11-02\w\outputs\CMM_Streamlit_ADP"
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

然后在这个目录的 `.streamlit` 文件夹内创建 `secrets.toml`，填写上述配置，执行：

```powershell
.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py
```

也支持通过环境变量 `ADP_APP_KEY` 配置密钥。本地 TOML 文件存在时，程序优先读取该文件里的值。

## 三、在网页中完成一次联调

1. 选择居民身份，填写测试手机号，点击“提交”。
2. 在档案操作中选择“开始新的筛查”，点击“提交”。
3. 页面将显示档案服务返回的筛查表单。填写后点击“提交筛查并生成报告”。提交会调用原档案保存接口，因此使用专用测试档案验证虚构样例。
4. 检查页面显示的模型概率、风险分层和报告正文。模型结果、报告均归档成功时，会显示对应提示。
5. 点击“下载本次报告”，确认能下载 Markdown 报告；在下方输入框测试报告追问。
6. 点击“返回档案操作”，选择“查看历次记录”，检查本次记录；“查看完整记录”使用服务端返回的记录编号。
7. 切换居民时点击侧栏“退出当前档案”，清除当前会话资料后重新登录。

筛查异常或网络中断后，通过“返回档案操作”核对历次记录，再获取新的筛查表单。程序不会自动重发写入请求。浏览器刷新可能丢失当前 Streamlit 会话，需要重新登录，已保存的记录仍由原档案服务保管。

## 四、部署到 Streamlit Community Cloud

### 1. 准备 GitHub 仓库

1. 登录 [GitHub](https://github.com/)，创建名为 `cmm-streamlit-adp` 的仓库，建议选择 Private，用于受限测试。
2. 将本目录中这些内容上传到仓库根目录，并提交到 `main` 分支：

   ```text
   streamlit_app.py
   adp_client.py
   requirements.txt
   README.md
   .gitignore
   secrets.toml.example
   .streamlit/config.toml
   ```

3. 本地生成的 `.venv` 和 `.streamlit/secrets.toml` 不上传。后者含真实密钥，云端使用下一步的 Secrets 设置。示例文件 `secrets.toml.example` 只有占位文字，可以上传。

如果通过网页上传，注意选择的是解压目录中的文件，而不是 ZIP 本身。若将源码整体放在仓库的子文件夹中，部署时入口路径也要相应改为 `子文件夹名/streamlit_app.py`。

### 2. 创建云端应用

1. 打开 [Streamlit Community Cloud](https://share.streamlit.io/)，用 GitHub 账号登录并授权访问刚创建的仓库。
2. 点击右上角 **Create app**，选择部署已有应用。
3. 填写仓库、分支和入口文件：

   | 配置项 | 内容 |
   | --- | --- |
   | Repository | 你的 GitHub 用户名 / cmm-streamlit-adp |
   | Branch | main |
   | Main file path | streamlit_app.py |

4. 打开 **Advanced settings**，Python 版本选择 **3.12**。
5. 在 **Secrets** 中填写：

   ```toml
   ADP_APP_KEY = "这里填你已发布ADP应用的真实AppKey"
   ```

6. 保存配置并点击 **Deploy**。部署完成后，打开分配给你的 `*.streamlit.app` 地址。

部署步骤依据：[Streamlit 官方部署说明](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)。密钥设置依据：[Secrets 管理](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)。

### 3. 设置测试访问范围

在云端应用的 Settings → Sharing 中，将 Who can view this app 设置为 **Only specific people can view this app**，按页面提示邀请测试人员。访问范围以当前平台支持为准：[官方分享设置](https://docs.streamlit.io/deploy/streamlit-community-cloud/share-your-app)。

本程序沿用原档案服务“手机号进入居民档案、接入码进入管理员入口”的验证逻辑。当前适合受限联调；面向居民正式开放前，需要为档案访问补充可靠的身份校验。Streamlit 会话隔离不替代后端的身份验证。

## 五、常见故障

| 页面现象 | 检查位置 |
| --- | --- |
| 提示配置 ADP_APP_KEY | 本地检查 `.streamlit/secrets.toml`；云端检查应用 Secrets，确认保存了真实值 |
| HTTP 401/403 | 检查 AppKey 是否属于当前应用，以及发布状态与 API 调用权限 |
| 未收到当前请求的工作流结果 | 检查应用是否为单工作流模式、绑定本工作流并发布了最新版本 |
| ADP 控制台能调试，网页失败 | 检查已发布版本、AppKey，并检查云端日志；本程序对接的是已发布 API |
| 提示字段类型尚未适配 | 档案服务返回了新控件类型，需要据其字段定义补充 `render_field` |
| 报告已生成但归档未确认 | 查看原 `/result` 接口和 ADP 归档节点响应；不要只根据报告正文判断保存成功 |
| 云端请求中断或超时 | 检查部署环境到 ADP API 的网络连通性、ADP 平台状态；提交后先核对历史记录 |

## 六、此次验证范围

完成本地八组自动检查，覆盖：ADP v2 请求结构、SSE 分段与多行事件、文本替换、完整响应、即时事件去重、过滤用户回显与思考消息、错误与网络中断处理，以及网页上的登录、32 项表单提交、报告、追问、历史记录和退出隔离。

这些检查使用模拟 ADP 响应，没有使用你的真实 AppKey 调用线上应用。截图已证明你在 ADP 控制台的预测、报告及归档链路成功；首次本地和云端 API 联调仍需按本文步骤完成。报告内容和指南引用分组需要另行核对，不以页面能显示报告作为医学内容已验证的依据。
