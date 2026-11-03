# CMM Streamlit：居民GNB12 / 管理员LR28

与本次生成的 `CMM_居民GNB12_管理员LR28_ADP导入包.zip` 配套。

| 身份 | 填写表单 | 模型 |
| --- | --- | --- |
| 居民 | 附件1的12项信息 | 附件1的GNB模型 |
| 管理员 | 原28项模型输入，加原有4项急症问题 | 原LR模型 |

页面从ADP返回的 `form_fields` 生成表单，保留每个选项原有编码，不在前端预测或给未采集的医疗数据补默认值。登录、档案操作、报告下载、追问及退出功能继续保留。

## 更新已经部署的应用

1. 先在ADP导入上述双角色工作流，将应用绑定到新版本并发布。
2. 解压本代码包，打开你现有的GitHub仓库。
3. 用本包中的 **`streamlit_app.py` 覆盖仓库中的同名文件**，提交到该Streamlit应用实际部署的分支。
4. 如果仓库中缺少 `adp_client.py`、`requirements.txt`，也把本包中的这两个文件一起上传到入口脚本所在目录。
5. 本包的 `adp_client.py` 和 `requirements.txt` 与此前提供的 `CMM_Streamlit_ADP` 版本一致。已有这两个文件的情况下，主要替换项只有 `streamlit_app.py`。
6. 回到Streamlit页面，等待代码更新后，点击“退出当前档案”，重新登录并获取新表单。入口文件路径仍然是 `streamlit_app.py`；若原来部署在仓库子目录，覆盖该子目录中的文件。

Community Cloud会同步部署分支中已提交的代码变化：[Streamlit官方更新说明](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/edit-your-app)。

上传GitHub的是解压后的源码文件，不能只上传ZIP作为应用入口。本代码包可以单独用于Streamlit，不要把ADP工作流ZIP上传为Python入口。

## AppKey配置

仍使用原来的配置项：

```toml
ADP_APP_KEY = "你的已发布ADP应用AppKey"
```

如果仍是同一个ADP应用，无需因为替换工作流而修改AppKey；如果换了应用，更新Streamlit应用设置中的Secrets。

本地运行时在 `.streamlit/secrets.toml` 中填写。真实 `secrets.toml` 不上传GitHub，云端在应用Secrets中设置：[Streamlit官方密钥说明](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)。包内只有不含真实密钥的 `secrets.toml.example`。

## 页面同步的变化

- 居民显示12项表单；管理员保留原有完整表单。身份取自服务端回执，前端不自行授权身份或选择预测接口。
- 结果展示按实际模型区分GNB和LR，GNB不再被描述成未来发病风险。
- GNB结果优先读取 `probability_percent` 和 `screen_positive`；同时兼容配套工作流提供的通用展示字段。分组取自后端，不在前端重新根据阈值判断。
- 追问时保留原始居民数据，并附上GNB问卷选项含义，避免将“性别1=男”等编码按原LR规则解读。
- 服务端返回 `role_unavailable` 时停止本次提交，返回档案操作核对，不使用同一个提交凭证重复发送。
- 网络中断后保留“核对提交状态”提示，不自动重试保存操作。
- 页面离开筛查或报告步骤时清空对应显示区域，防止旧表单或旧报告残留。
- 报告下载文件名区分GNB与LR。

## 验收顺序

1. 选择居民登录，开始新的筛查，应显示12项信息。
2. 完整填写并提交，应显示GNB结果和报告；检查模型结果和报告归档提示。
3. 返回档案操作，查看历次记录和完整记录。
4. 退出当前档案，使用管理员入口重新登录，按原方式选择居民并开始筛查；应显示原有28项模型输入及4项急症问题，结果来自LR。
5. 测试报告下载、追问和退出后重新登录。

如果居民仍显示旧表单，页面会提示检查ADP工作流绑定和发布版本。前端不会把旧表单的数据静默转换成12项，也不会用GNB替代管理员LR。

如果出现 `role_unavailable`，检查档案服务 `/save` 的成功回执是否返回 `role`。如果出现 `save_failed`，检查档案服务是否能保存12项数据。这属于配套工作流依赖的云端接口兼容性，不能通过前端补造血压或化验值解决。

## 本地启动

双击 `start_local.bat`。首次会创建密钥配置文件，填写并保存AppKey后再次启动。

或在本目录执行：

```powershell
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```

## 验证范围

本次通过15项本地检查，使用模拟ADP响应和Streamlit AppTest覆盖居民、管理员两条页面路径、字段编码、结果展示、追问、历史记录、退出隔离及异常提交状态，并核对现有ADP客户端兼容性。没有使用真实AppKey调用云端，也未直接修改GitHub仓库或已部署应用。
