# 择木

可独立部署的静态求职看板。无需 npm 安装、数据库、API Key 或登录。中文搜索、城市和职能筛选、设备本地收藏、岗位详情、公司观察及复核到期视图。此项目从原站第 28 版迁出，沿用部分原 CSS，以原生 JavaScript 重写交互。它不依赖原站服务。

**公开边界**　docs/ 及其中的 JSON 均可下载。noindex 只提示搜索引擎，不控制访问。不要上传私有备份。私有 GitHub 仓库也可能生成公开网站。若要保留原站私密性，请先只在本机预览，配置并验证访问保护后再放入真实数据。

## 项目结构

```text
zemu/
  .github/workflows/check.yml   推送和 PR 检查
  .gitignore
  AGENTS.md                     AI 协作规范
  README.md
  vercel.json                   校验并只发布 docs
  docs/
    index.html
    style.css
    app.js
    data/dashboard.json         唯一发布数据
  scripts/
    check.mjs                   静态目录与数据检查
    test.mjs                    HTTP、根路径和子路径模拟测试
```

## 本地打开

解压，进入含 README.md 的目录。需要 Python 3，检查脚本使用 Node.js 22+。Windows 可用 py -3 替换 python3。

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory docs
```

打开 http://127.0.0.1:8000/ 。直接双击 HTML 时浏览器可能禁止 fetch。另开终端执行 AGENTS.md 中三条检查命令。测试不访问第三方，也不判断实际招聘状态。首次发布请用手机和电脑检查页面、筛选、收藏、外链和控制台。

## GitHub → Vercel

仓库为 [LifelongLazyLearner/zemu](https://github.com/LifelongLazyLearner/zemu)。首次合并前先校验迁移 PR。后续修改遵循 AGENTS.md。

1. 在 https://vercel.com/new 用 GitHub 登录，授权这个仓库并 Import。个人非商业使用选择 Hobby，Root Directory 选仓库根目录，Framework Preset 选 Other。保留 vercel.json 的校验命令和输出目录 docs，无需安装命令或环境变量。点击 Deploy。检查 Settings → Environments → Production 的分支是 main。
2. 打开项目显示的 .vercel.app 地址，访问相同域名的 /data/dashboard.json，确认两者都能载入。用无痕窗口验证实际访问范围。再通过一条小 PR 验证合并后的 Production 部署与 main 的提交一致。私有仓库的其他作者可能受 Hobby 身份限制，由已连接的仓库主人检查并合并，必要时使用本人署名的合并提交。
3. 回滚时对导致异常的 PR 使用 Revert 并合并回滚 PR。保留旧站直至验证通过。

## GitHub Pages 备选

GitHub Free 使用公开仓库，仓库文件和历史也将公开。Settings → Pages → Deploy from a branch → main → /docs → Save。使用设置页生成的 URL，包括项目子路径。无需修改静态文件或手写部署工作流。两种托管任选一种。

## 数据约定

直接查看 docs/data/dashboard.json 中的真实条目作为模板。只有内容变化时才编辑 JSON。字段名区分大小写。

| 范围 | 格式和语义 |
| --- | --- |
| 根 | schemaVersion 为数值 1，checkedAt 是 UTC ISO 时间，jobs、companies、watchlist 均为数组 |
| jobs 身份 | id 为稳定唯一字符串，company 与档案 name 完全一致时自动关联，title 保留原文，family 是职能字符串 |
| jobs 地点 | cities 为非空字符串数组，pool 为 local 或 remote，mode 说明实际办公和居住限制 |
| jobs 核验 | source 为 official 或既有 Jobicy。url 为来源直链。official 另需 applyUrl、evidence，均为 HTTPS。邮箱申请用载有申请说明的官方 HTTPS 页面 |
| jobs 内容 | roleSummary 为中文摘要。可选 experience、salary、category、sector。signals 的 hours、flexibility、autonomy、international 使用 evidence 或 unknown |
| jobs 日期 | verifiedAt 为 YYYY-MM-DD，reviewUntil 为 UTC ISO 时间，以 Z 结尾。页面加载和筛选时按设备时钟分组。过期项仍在公开 JSON 中，待复核视图可读 |
| companies | name、product、audience、source 必填。新档案补 checkedOn 日期，可选 legalName、extraSource、remoteEligibility（含 text 和 source）。历史缺失核查日不推测 |
| watchlist | employer、category、careers 必填，可选 presenceUrl。仅为官方招聘入口，不代表在招 |

本次来源为 2026-12-11 的可见数据和公司目录。三条 Jobicy 记录按原站 48 小时窗口计算复核时间。其余沿用目录时间。历史数据未逐岗重新招聘核验。数据过期后仍能从待复核查看。

## 迁移与交接

- 数据流为核实来源 → 新分支修改 JSON → PR → 检查和合并 → 自动部署。仓库 main 是唯一正式版本。每个协作工具需单独获得对应仓库权限。没有 GitHub 写入能力的工具只提供补丁。
- 静态版本不提供原站登录、在线编辑、定时抓取或 /api/*。原站任务不会写入 GitHub。首次上线验收后再将旧任务写入目标切换为分支和 PR，关闭旧写入，避免双写。上线前对比导出时间之后的变化。
- 收藏使用浏览器 localStorage，原域名的收藏不会自动搬迁。私有目录备份仅用于本地对照，不能直接作为 dashboard.json。
- 参考 [Vercel Git](https://vercel.com/docs/git/vercel-for-github)、[Hobby](https://vercel.com/docs/plans/hobby)、[GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/creating-a-github-pages-site)。

## 公开站点安全

匿名访客可以下载全部发布数据。搜索、筛选和收藏由浏览器处理，不向应用服务器提交。共用设备可通过清除站点数据删除收藏。托管平台可能处理请求日志。

scripts/privacy.mjs 限制数据字段和链接参数，检查常见联系方式及凭据。scripts/check.mjs 同时限制发布文件、检查静态资源。JSON 使用两个空格的标准 JSON.stringify 格式。运行 node scripts/privacy.test.mjs 验证拒绝样例。自动检测不能识别所有人名、上下文或伪装信息，合并前仍须查看原始差异。不要在公开日志中复制可疑值。

Vercel 通过 vercel.json 设置安全响应头。迁移到其他平台时应重新配置并核验这些头。若发现泄露，先移除内容并重新部署，检查旧部署、提交历史和缓存，撤销暴露凭据并核验访问范围。
