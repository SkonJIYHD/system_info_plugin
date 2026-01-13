# System Info Plugin

获取系统信息和 MaiBot 版本信息，并以图片形式展示。

## 功能特性

- 🖥️ 显示系统硬件信息（CPU、内存、磁盘）
- 🌍 多语言支持（中文、英文、日文、韩文）
- 🎨 自动生成系统状态图片
- ⚙️ 配置文件自动生成
- 📝 支持语言参数切换

## 安装

确保已安装依赖：

```bash
pip install -r requirements.txt
```

## 使用

发送命令获取系统信息：

```
/info
```

指定语言：

```
/info en    # 英文
/info ja    # 日文
/info ko    # 韩文
```

## 配置

配置文件位于 `config.toml`，首次运行会自动生成。

## 依赖

- psutil >= 5.9.0
- matplotlib >= 3.7.0
- toml >= 0.10.2