# 发布静态演示

GitHub Pages 使用 main 分支的 /docs 文件夹。网页与本地 FastAPI 服务完全分离，公开演示无需模型密钥。目录只包含首页、样本工作台、脱敏样表、截图和图标许可。

1. 将项目根目录的文件提交至 GitHub 仓库。确保仓库首页直接显示 README.md，且 docs/index.html 位于仓库根目录下的 docs 文件夹。
2. 在 Settings → Pages → Build and deployment 选择 Deploy from a branch，再选择 main 和 /docs，保存。
3. 在 Actions 中查看 Pages 部署任务，完成后访问 Settings → Pages 给出的链接。若用户名或仓库名不同，请先更新 README.md 和 docs/index.html 中的仓库与站点地址，保留路径大小写。

本地预览可在项目根目录运行 `python -m http.server 8000 --bind 127.0.0.1 --directory docs`，打开 http://127.0.0.1:8000/ 。

修改前端或公开样本后，执行 `python -m tools.demo` 重新生成演示和样表。检查导出的内容，再提交 docs 下的变化。严禁将本地数据库、真实业务档案和密钥放入此目录。

参考 [GitHub Pages 发布源配置](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)。

