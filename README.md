# 心有灵析 Streamlit前端

将本文件夹内文件放到GitHub仓库根目录，覆盖旧前端。主文件仍是 `streamlit_app.py`。

必须一起上传 `streamlit_app.py`、`adp_client.py`、`ui_helpers.py`、`styles.css`、`requirements.txt`。建议保留 `.streamlit/config.toml` 和 `.gitignore`。

Streamlit的Secrets继续使用原来的 `ADP_APP_KEY`，无需填写新的密钥。不要把真实 `secrets.toml` 上传GitHub。

历史记录已有直接查看按钮。前端兼容原服务的文本列表，也支持新版云函数返回的结构化记录。完整报告是否存在以服务实际返回为准；未归档记录会明确提示，不会补造报告。

居民表单12项及医务人员表单28项加4项急症询问沿用原协议。页面显示“医务人员”，内部权限值 `admin` 和旧接口选项值保留，以兼容原身份验证服务。

本地使用前安装依赖：`python -m pip install -r requirements.txt`。将示例配置复制为 `.streamlit/secrets.toml` 并在本机填写真实AppKey，然后运行 `python -m streamlit run streamlit_app.py`。
