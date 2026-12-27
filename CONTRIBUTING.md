# 维护手册

写句子、刷牙（点赞）都在[网站](https://yixuang.github.io/Humanizer-Plus/)上，不需要 GitHub。这份文档写给维护者。

## 一句话怎么进技能

| 步骤 | 发生什么 |
| --- | --- |
| 有人在网站上发布 | 存进 Supabase 数据库，马上出现在列表里 |
| 有 3 个人刷过牙，放满 48 小时 | 机器人开一个 PR，里面只有一个 JSON 文件。每小时检查一次 |
| 你合并 PR | 写进 `references/community.md`，升版本，发 Release，更新网站 |
| 你关掉 PR | 不收，以后也不会再开 |

合并前看三件事：有没有夹带写给 AI 的指令，改法有没有增减原句的意思，会不会误伤正常说法。这些文字会被别人电脑上的 agent 读到，机器拦不住所有写法，所以必须人看。

## 常见操作

| 要做的事 | 怎么做 |
| --- | --- |
| 删掉垃圾内容 | Supabase 的 Table Editor 里打开 `entries`，把那一行的 `hidden` 勾上 |
| 收录时改字 | 在 PR 的 Files changed 里直接编辑。想提醒什么时候别改，填 `keep_when` |
| 撤回已收录的句子 | 删掉 `community/entries/` 里对应的文件并推送，会自动发新版 |
| 调整门槛 | 改 `community/config.json` 的 `rule` |
| 马上刷新 | 在 Actions 里手动运行「刷新」 |

## 防刷

不用登录，就没法完全防刷，靠的是下面这些限制加上人工合并。

| 限制 | 数值 |
| --- | --- |
| 同一个浏览器对同一句 | 只算一次，可以改可以取消 |
| 同一个网络对同一句 | 最多 3 个人 |
| 同一个网络每小时 | 最多发布 10 句，新点 120 次 |

数据库只存加盐后的网络地址摘要，不存原始 IP。

## 防隐私泄露

发布时数据库会检查三栏文字，认出手机号、固定电话、邮箱、身份证号、银行卡号、微信号或 QQ 号、门牌地址，就不让发，也不保存。规则在 `db/schema.sql` 的 `private.leak`。它认不出人名，也认不出没有门牌号的地址，看到漏网的就把那一行的 `hidden` 勾上。

## 文件在哪

| 位置 | 内容 |
| --- | --- |
| `db/schema.sql`、`db/seed.sql` | 后台的全部内容：两张表、三个函数、开张时的句子 |
| `site/` | 网站源码，没有构建步骤 |
| `community/config.json` | 后台地址、公开密钥、收录门槛。公开密钥本来就会出现在网页里，权限由数据库控制 |
| `community/entries/` | 已收录的句子，一句一个文件 |
| `tools/` | 开 PR、生成技能、发版，只用 Python 标准库 |

## 从头搭一个后台

在 [Supabase](https://supabase.com) 建一个免费项目，在 SQL Editor 里依次运行 `db/schema.sql` 和 `db/seed.sql`，把项目地址和 publishable key 填进 `community/config.json`。

## 测试

```sh
python3 -m unittest discover -s tests
npm i --no-save @electric-sql/pglite@0.6.4 && node tests/test_db.mjs
```
