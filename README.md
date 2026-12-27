# ZipMate · 压缩解压缩小软件

一个轻量、免配置的桌面压缩解压工具：**ZIP 压缩 + 多格式解压（含 RAR）**，支持 AES-256 加密、分卷、拖拽操作与 Windows 右键菜单。

---

## 功能一览

| 能力 | 说明 |
| --- | --- |
| **压缩** | 固定 ZIP 格式；AES-256 密码加密；压缩级别 1~9（CLI 支持 0~9，默认 6） |
| **分卷压缩** | 按 1 / 10 / 50 / 100 / 500 MB 或自定义大小切片，生成 `xxx.zip.001 / .002 ...` |
| **解压** | ZIP、TAR、TAR.GZ（`.tgz`）、TAR.BZ2（`.tbz2` / `.tbz`）、**RAR**（RAR4 / RAR5） |
| **加密解压** | ZIP 支持 AES-256 与 ZipCrypto；RAR 支持密码（由外部工具处理） |
| **RAR 分卷** | 支持原生 `.part01.rar` / `.r00` 分卷，拖入首卷自动解压全部 |
| **合并分卷** | 将本软件切出的 `.001 / .002 ...` 合并还原为原始 ZIP |
| **图形界面** | 压缩 / 解压 / 合并分卷三页签；拖拽添加；上下可拖动分隔条；进度条 + 操作日志 |
| **兼容性** | 中文文件名、空目录、嵌套目录保真 |
| **安全防护** | 拦截 zip-slip / tar-slip 路径穿越；打包时跳过符号链接 |
| **Windows 右键菜单** | 一键安装/卸载，写入 HKCU，**不需要管理员权限** |
| **命令行** | 完整 CLI 参数，便于脚本批处理 |

---

## 快速开始

### 方式一：直接使用 Windows 独立 exe（推荐）

从 [GitHub Actions](https://github.com/lixuehaishark1488/ZipMate/actions) 最新构建下载的 `ZipMate.exe`（或通过 Artifacts `ZipMate-Windows` 获取），单文件约 48 MB，**无需安装 Python**。

```bat
ZipMate.exe                       :: 打开图形界面
ZipMate.exe --install-menu        :: 安装「使用 ZipMate 压缩 / 解压」右键菜单
ZipMate.exe --uninstall-menu      :: 卸载右键菜单
ZipMate.exe --tools               :: 查看本机 RAR 解压工具探测结果
```

### 方式二：从源码运行（开发 / 跨平台）

环境要求：**Python 3.10+**（推荐 3.11 / 3.12），macOS / Windows / Linux 均可。

```bash
python -m pip install -r requirements.txt
python app.py
```

> macOS / Linux 上解压 RAR 需另装外部工具（见「RAR 解压依赖」）；右键菜单集成仅支持 Windows 打包版。

---

## 图形界面使用

- **压缩页**：拖入文件或文件夹 → 选择密码 / 分卷大小 / 输出路径 → 点「开始压缩」
- **解压页**：拖入压缩包（或分卷首卷）→ 填写密码（如有）→ 点「开始解压」
- **合并分卷页**：选择任意一卷（如 `xxx.zip.001`）→ 自动按序收集同目录全部分卷并合并
- **窗口调整**：上下拖动「标签页区」与「进度/日志区」之间的分隔线即可调整比例；窗口最小尺寸 `400×300`，内容区带滚动兜底
- 输出路径留空时，默认保存到源文件所在目录

---

## 命令行用法

无参数启动 GUI；带参数则执行对应命令。

```bash
# 压缩（ZIP + AES-256 + 50 MB 分卷）
ZipMate.exe --compress "D:\资料" --out "D:\资料.zip" --password 123456 --volume-mb 50

# 解压（自动识别格式；分卷可直接指定 .001 首卷）
ZipMate.exe --extract "D:\资料.zip.001" --out "D:\解压结果" --password 123456

# 合并本软件生成的分卷
ZipMate.exe --merge "D:\资料.zip.001" --out "D:\资料.zip"
```

| 参数 | 说明 |
| --- | --- |
| `--compress PATH [PATH ...]` | 压缩一个或多个文件/文件夹 |
| `--extract ARCHIVE` | 解压压缩包或分卷首卷 |
| `--merge VOLUME` | 合并分卷，参数为任一分卷路径 |
| `--out PATH` | 输出文件或目标目录 |
| `--fmt zip` | 压缩格式（固定 ZIP） |
| `--password` | 加密 / 解压密码 |
| `--level 0-9` | 压缩级别，默认 6 |
| `--volume-mb N` | 分卷大小（MB） |
| `--tools` | 显示本机 RAR 解压工具探测结果 |
| `--install-menu` / `--uninstall-menu` | 安装 / 卸载 Windows 右键菜单 |
| `--context PATH` | 右键菜单回调：载入路径并打开界面 |

---

## RAR 解压依赖

RAR 是专有格式，本软件**只做 RAR 解压，不做 RAR 压缩**。解压按以下顺序自动探测外部工具：

1. `7z` / `7za` / `7zz`（7-Zip，支持 RAR4 / RAR5，Windows 建议装免费的 [7-Zip](https://www.7-zip.org/)）
2. `unrar`（WinRAR 自带命令行工具）
3. `unar`
4. `bsdtar`（不支持带密码的 RAR）

- Windows 会自动检查 `C:\Program Files\7-Zip\7z.exe` 与 `C:\Program Files (x86)\7-Zip\7z.exe`
- macOS 可执行 `brew install sevenzip`
- 自定义路径可用环境变量 `ZIPMATE_7Z`、`ZIPMATE_7ZZ`、`ZIPMATE_UNRAR`，或统一放到 `ZIPMATE_TOOL_DIR` 指定目录
- 界面「解压页」会实时显示探测状态；命令行执行 `--tools` 可查看

---

## 构建 Windows 独立 exe

PyInstaller **不能跨平台编译**：macOS 上无法直接生成 Windows exe，需在 Windows 环境或 GitHub Actions 构建。

### 方式一：GitHub Actions（最省事）

进入仓库 **Actions → Build Windows EXE → Run workflow**，等待约 2 分钟，在 Artifacts 中下载 `ZipMate-Windows`。
推送 `v*` 标签到 `main` 也会自动触发构建（推送普通提交不会自动触发）。

### 方式二：Windows 本机一键打包

1. 安装 Python 3.10 ~ 3.12，勾选 **Add to PATH**
2. 双击 `build.bat`，自动创建 `.venv`、安装依赖并调用 `ZipMate.spec` 打包
3. 成品：`dist\ZipMate.exe`

---

## 项目结构

```text
ZipMate/
├── app.py                        # 入口：GUI / CLI / 右键菜单回调
├── ZipMate.ico                   # 应用图标
├── ZipMate.spec                  # PyInstaller 打包配置
├── build.bat                     # Windows 一键打包脚本
├── requirements.txt              # 运行依赖（PySide6、pyzipper）
├── .github/workflows/
│   └── build-windows.yml         # GitHub Actions 自动构建
├── core/
│   ├── archive.py                # 压缩/解压核心 API、格式识别、路径穿越校验
│   ├── splitter.py               # 分卷切片与合并
│   ├── external.py               # 外部工具探测与 RAR 解压
│   └── registry.py               # Windows HKCU 右键菜单注册
├── ui/
│   └── main_window.py            # PySide6 主界面与后台工作线程
└── tests/
    ├── test_archive.py           # 核心引擎与 CLI 测试
    ├── test_gui.py               # GUI 布局与线程链路测试
    └── test_rar.py               # RAR 解压相关测试
```

核心 Python API：

```python
from core import compress, extract_archive, merge_volumes, detect_format, tool_status

files = compress(["资料"], "资料.zip", password="123456", volume_mb=50)
names = extract_archive(files[0], "解压结果", password="123456")
```

---

## 测试

```bash
python -m pip install pytest
python -m pytest -q tests/
```

共 18 项测试，覆盖四格式往返、AES-256 加解密、分卷与缺卷校验、路径穿越拦截、中文路径、CLI 端到端、GUI 后台线程与窗口缩放、RAR 解压（中文 / 加密 / 原生分卷，用真实 `rar` + `7zz` 验证）。

---

## 常见坑与风险提示

- **AES-256 加密 ZIP**：7-Zip / WinRAR / Bandizip / ZipMate 均可解压，但 **Windows 自带资源管理器不支持 AES 加密 ZIP**，请用本软件或 7-Zip 打开。
- **分卷格式**：本软件压缩分卷为自定义 `.zip.001 / .002` 切片，需用本软件的「合并分卷」或直接拖 `.001` 到解压页，**不能用系统解压器直接打开**；RAR 原生 `.partN.rar` 分卷则直接拖首卷即可。
- **RAR 解压需外部工具**：未安装 7-Zip / unrar / unar 时会明确提示，装上即可，无需重装 ZipMate。
- **不提供 RAR 压缩**：7-Zip 官方仅能解压 RAR、不能创建；如需 RAR 压缩包请用 WinRAR，日常建议直接用 ZIP。
- **右键菜单仅在 Windows 打包版可用**：源码运行模式下注册会提示需要 exe；写入的是当前用户 `HKCU`，不影响系统其他账户。
- **dev / prod 区分**：开发调试用 `python app.py`，测试覆盖 `pytest`；正式分发只给 `dist\ZipMate.exe`，避免用户自行配 Python 环境。
