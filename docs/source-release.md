# 源码发布身份与验签
<!-- Source: pcyamzguy12138/weintek-hmi-mcp -->

`pcyamzguy12138/weintek-hmi-mcp` 是公共 MCP 源码的来源代号，该代号本身不能证明发布者身份，也不代表客户工程由该账号设计。Python 源文件的注释与 Markdown 标题下的 HTML 注释是可复制、可删除的来源线索，不能代替密码学验签。

## 给下载者

v1.12.1 首次公开版本提供 SHA-256 校验，未使用发布者私钥签名。以下验签步骤仅适用于另有 SSH 签名标签的版本；散列相符不等于发布身份已签名。

验签需要 Git、支持 SSH 签名的 OpenSSH、Python 3.11+、发布用的源码 ZIP，以及包含对应标签的 Git 仓库。通过独立可信渠道核对发布者 Ed25519 公钥的指纹；不要信任只从待验 ZIP 里拿到的公钥或验签程序。在可信的工具副本下运行以下命令，当前工作目录设为包含标签的仓库：

```powershell
python C:/trusted/tools/source_release.py verify v1.12.0 ./weintek-hmi-mcp-1.12.0.zip C:/trusted/publisher.pub
```

只有显示 `VERIFIED` 且退出码为 0 才通过。它同时检查签名标签、发布者公钥、标签指向的提交和这个 ZIP 的字节。GitHub 自动生成的 Source code ZIP 不保证与发布附件字节相同。缺少正式标签或可信公钥时，只能称为未验签候选版。

## 给发布者

以下操作只在本地执行，不推送。准备阶段不需要私钥，不读取未提交改动，输出目录必须是新的：

```powershell
python scripts/source_release.py prepare ../candidate-v1.12.0
Get-Content ../candidate-v1.12.0/release-message.txt
```

核对清单中的提交与 ZIP 哈希后，把下面的 `<commit>` 替换成清单里的完整提交号。使用你自己保管的 Ed25519 发布密钥；已有密钥可复用，不需要把私钥交给 MCP 或提交进仓库：

```powershell
git -c gpg.format=ssh -c user.signingkey=C:/keys/release_key tag -s -F ../candidate-v1.12.0/release-message.txt v1.12.0 <commit>
python scripts/source_release.py verify v1.12.0 ../candidate-v1.12.0/weintek-hmi-mcp-1.12.0.zip C:/keys/release_key.pub
```

需要新密钥时，可自行运行 `ssh-keygen -t ed25519 -f C:/keys/release_key` 并设置口令；用 `ssh-keygen -lf C:/keys/release_key.pub` 查看并单独公布指纹。仅发布公钥、已签标签和验过的附件。这里不为 Excel、HTML、CMTP、CXOB 或第三方素材签署工程作者身份。
