"""
system_info_plugin - 系统信息插件

功能：
- 获取系统硬件状态信息
- 支持双系统字体自动切换
- 配置文件自动生成
- 多语言(i18n)支持

支持的语言: zh-CN, en, ja, ko
"""

import os
import sys
import platform
import base64
import json
from io import BytesIO
from typing import Tuple, Optional, List, Type, Dict, Any

import matplotlib.pyplot as plt
import matplotlib.patches as patches

from src.plugin_system import (
    BasePlugin,
    register_plugin,
    BaseCommand,
    ComponentInfo,
    ConfigField,
    PythonDependency,
)
from src.common.logger import get_logger
from src.config.config import MMC_VERSION
from src.plugin_system.apis import config_api

# 尝试导入psutil获取系统资源信息
psutil_available = False
try:
    import psutil
    psutil_available = True
except ImportError:
    pass

logger = get_logger("system_info_plugin")


class I18nManager:
    """国际化管理器"""
    
    _instance = None
    _translations: Dict[str, Dict[str, str]] = {}
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._load_translations()
        return cls._instance
    
    def _load_translations(self):
        """加载翻译文件"""
        i18n_path = os.path.join(os.path.dirname(__file__), "i18n")
        
        for file_name in os.listdir(i18n_path):
            if file_name.endswith('.json'):
                locale = file_name.replace('.json', '')
                file_path = os.path.join(i18n_path, file_name)
                try:
                    with open(file_path, 'r', encoding='utf-8') as f:
                        self._translations[locale] = json.load(f)
                except Exception as e:
                    logger.warning(f"加载翻译文件失败 {file_name}: {e}")
    
    def get(self, key: str, locale: str = "zh-CN") -> str:
        """获取翻译文本"""
        try:
            return self._translations.get(locale, {}).get(
                key, 
                self._translations.get("zh-CN", {}).get(key, key)
            )
        except Exception:
            return key
    
    def get_all(self, locale: str = "zh-CN") -> Dict[str, str]:
        """获取所有翻译"""
        return self._translations.get(locale, {})


# 全局i18n实例
i18n = I18nManager()


class FontManager:
    """字体管理器 - 支持双系统自动切换"""
    
    # Windows字体映射
    WINDOWS_FONTS = [
        'Microsoft YaHei',
        'SimHei',
        'Microsoft JhengHei',
        'Microsoft YaHei UI',
        'Noto Sans CJK SC',
    ]
    
    # Linux/Unix字体映射
    LINUX_FONTS = [
        'Noto Sans CJK SC',
        'Noto Sans CJK',
        'WenQuanYi Micro Hei',
        'WenQuanYi Zen Hei',
        'Droid Sans Fallback',
        'Source Han Sans CN',
        'AR PL UMing CN',
    ]
    
    # macOS字体映射
    MACOS_FONTS = [
        'PingFang SC',
        'Heiti SC',
        'Apple LiGothic Medium',
    ]
    
    # 通用回退字体
    FALLBACK_FONTS = [
        'Arial',
        'DejaVu Sans',
        'sans-serif',
    ]
    
    @classmethod
    def get_system_font_list(cls) -> List[str]:
        """根据操作系统获取合适的字体列表"""
        system = platform.system()
        
        if system == 'Windows':
            return cls.WINDOWS_FONTS + cls.FALLBACK_FONTS
        elif system == 'Darwin':  # macOS
            return cls.MACOS_FONTS + cls.WINDOWS_FONTS + cls.FALLBACK_FONTS
        else:  # Linux/Unix
            return cls.LINUX_FONTS + cls.WINDOWS_FONTS + cls.FALLBACK_FONTS
    
    @classmethod
    def configure_matplotlib_fonts(cls):
        """配置matplotlib字体"""
        font_list = cls.get_system_font_list()
        
        # 设置matplotlib字体
        plt.rcParams['font.sans-serif'] = font_list
        plt.rcParams['axes.unicode_minus'] = False
        
        # 尝试查找可用字体
        available_fonts = []
        for font in font_list:
            if font in plt.rcParams['font.sans-serif']:
                available_fonts.append(font)
        
        if not available_fonts:
            logger.warning("未找到中文字体，将使用默认字体")
        
        return available_fonts


class ConfigGenerator:
    """配置文件自动生成器"""
    
    DEFAULT_CONFIG = {
        "plugin": {
            "enabled": True,
            "language": "zh-CN",
            "theme": "light",
            "show_footer": True,
        },
        "display": {
            "cpu": True,
            "memory": True,
            "disk": True,
            "python_version": True,
            "bot_version": True,
        },
        "fonts": {
            "prefer_windows_fonts": False,
            "custom_font_list": [],
        }
    }
    
    @classmethod
    def get_config_path(cls) -> str:
        """获取配置文件路径"""
        return os.path.join(os.path.dirname(__file__), "config.toml")
    
    @classmethod
    def generate_config(cls) -> bool:
        """生成默认配置文件"""
        config_path = cls.get_config_path()
        
        if os.path.exists(config_path):
            return True
        
        try:
            import toml
            with open(config_path, 'w', encoding='utf-8') as f:
                toml.dump(cls.DEFAULT_CONFIG, f)
            logger.info(f"已生成默认配置文件: {config_path}")
            return True
        except Exception as e:
            logger.error(f"生成配置文件失败: {e}")
            return False
    
    @classmethod
    def get_config(cls) -> Dict[str, Any]:
        """读取配置"""
        config_path = cls.get_config_path()
        
        if not os.path.exists(config_path):
            cls.generate_config()
        
        try:
            import toml
            with open(config_path, 'r', encoding='utf-8') as f:
                return toml.load(config_path)
        except Exception as e:
            logger.warning(f"读取配置文件失败，使用默认配置: {e}")
            return cls.DEFAULT_CONFIG


class SystemInfoCommand(BaseCommand):
    """系统信息Command - 响应/info命令"""

    command_name = "info"
    command_description = "获取系统硬件状态信息"
    command_pattern = r"^/info(?:\s+(?P<lang>\w{2}(?:-\w{2})?))?$"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.config = ConfigGenerator.get_config()
        self.locale = self._get_locale()
    
    def _get_locale(self) -> str:
        """获取语言设置"""
        try:
            # 从配置获取语言
            lang = self.config.get("plugin", {}).get("language", "zh-CN")
            
            # 从命令参数获取语言
            args = self.get_args()
            if args.get("lang"):
                lang = args.get("lang")
            
            # 验证语言是否支持
            supported = ["zh-CN", "en", "ja", "ko", "zh", "en-US", "ja-JP", "ko-KR"]
            if lang not in supported:
                # 映射到支持的语言
                lang_map = {
                    "zh": "zh-CN",
                    "en": "en",
                    "en-US": "en",
                    "ja": "ja",
                    "ja-JP": "ja",
                    "ko": "ko",
                    "ko-KR": "ko",
                }
                lang = lang_map.get(lang, "zh-CN")
            
            return lang
        except Exception:
            return "zh-CN"

    async def execute(self) -> Tuple[bool, Optional[str], int]:
        try:
            # 确保配置文件存在
            ConfigGenerator.generate_config()
            
            if not psutil_available:
                return True, i18n.get("error_psutil_missing", self.locale), 1
            
            system_info = self._get_system_info()
            image_base64 = self._generate_info_image(system_info)
            
            if image_base64:
                await self.send_image(image_base64)
                return True, i18n.get("success_sent", self.locale), 1
            
            return True, i18n.get("error_image_failed", self.locale), 0
        except Exception as e:
            logger.error(f"执行失败: {str(e)}")
            return False, f"{i18n.get('error_failed', self.locale)}: {str(e)}", 0

    def _get_system_info(self) -> dict:
        """获取系统信息"""
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage('/')
        
        return {
            'os_type': i18n.get(f"os_{platform.system().lower()}", self.locale),
            'os_version': platform.platform(),
            'cpu_physical': psutil.cpu_count(logical=False),
            'cpu_total': psutil.cpu_count(logical=True),
            'cpu_usage': f"{psutil.cpu_percent(interval=0.5)}%",
            'mem_used_percent': f"{mem.percent}%",
            'mem_total': f"{mem.total / (1024**3):.2f} GB",
            'mem_available': f"{mem.available / (1024**3):.2f} GB",
            'disk_usage': f"{disk.percent}%",
            'disk_total': f"{disk.total / (1024**3):.2f} GB",
            'python_version': sys.version.split('\n')[0][:55],
            'bot_version': MMC_VERSION,
        }

    def _draw_row(self, ax, renderer, x, y, label, value, is_long=False, step=0.052):
        """核心绘制逻辑：处理单行对齐"""
        ax.scatter(x, y, s=40, color='#2c2c2c', zorder=10)
        t_label = ax.text(x + 0.025, y, f"{label}: ", fontsize=15, color='#2c2c2c', va='center')
        
        bbox = t_label.get_window_extent(renderer)
        inv = ax.transData.inverted()
        label_width = inv.transform(bbox)[1][0] - inv.transform(bbox)[0][0]
        
        if value:
            bg_color, text_color = '#f0f2f5', '#4a4a4a'
            if '%' in str(value):
                try:
                    if float(value.replace('%', '')) > 80:
                        bg_color, text_color = '#fee2e2', '#ef4444'
                except: pass

            pill_x = x + 0.025 + label_width + 0.01
            f_size = 11 if is_long else 13
            t_val = ax.text(pill_x, y, f" {value} ", fontsize=f_size, color=text_color, va='center')
            t_val.set_bbox(dict(facecolor=bg_color, edgecolor='none', boxstyle='round,pad=0.3'))
        
        return y - step

    def _generate_info_image(self, data: dict) -> str:
        """生成系统信息图片"""
        try:
            # 配置字体
            FontManager.configure_matplotlib_fonts()
            
            fig = plt.figure(figsize=(8.5, 11), facecolor='white', dpi=140)
            ax = fig.add_axes([0, 0, 1, 1])
            ax.set_axis_off()
            ax.set_xlim(0, 1)
            ax.set_ylim(0, 1)
            
            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()
            
            # 获取本地化文本
            t = lambda key: i18n.get(key, self.locale)
            bot_name = config_api.get_global_config("bot.nickname", "麦麦")
            left, cur_y = 0.08, 0.92
            
            # 标题栏
            title_y = cur_y 
            ax.text(left, title_y, bot_name, fontsize=48, fontweight='bold', va='baseline') 
            cur_y = title_y - 0.03  
            ax.plot([left, 0.92], [cur_y, cur_y], color='#e5e7eb', lw=2)
            cur_y -= 0.03
            ax.plot([left, 0.92], [cur_y, cur_y], color='#2c2c2c', lw=4)
            cur_y -= 0.05

            # 内容定义(使用本地化文本)
            items = [
                ("SECTION", t("section_system"), None, False),
                ("ROW", t("label_os_type"), data['os_type'], False),
                ("ROW", t("label_os_version"), data['os_version'], True),
                ("SEP", None, None, False),
                ("SECTION", t("section_hardware"), None, False),
                ("ROW", t("label_cpu_physical"), str(data['cpu_physical']), False),
                ("ROW", t("label_cpu_total"), str(data['cpu_total']), False),
                ("ROW", t("label_cpu_usage"), data['cpu_usage'], False),
                ("SEP", None, None, False),
                ("SECTION", t("section_memory"), None, False),
                ("ROW", t("label_mem_used"), data['mem_used_percent'], False),
                ("ROW", t("label_mem_total"), data['mem_total'], False),
                ("ROW", t("label_mem_available"), data['mem_available'], False),
                ("SEP", None, None, False),
                ("SECTION", t("section_storage"), None, False),
                ("ROW", t("label_disk_usage"), data['disk_usage'], False),
                ("ROW", t("label_disk_total"), data['disk_total'], False),
                ("ROW", t("label_python_version"), data['python_version'], True),
                ("ROW", t("label_bot_version"), data['bot_version'], False),
            ]

            # 动态步长计算
            available_space = cur_y - 0.16
            row_step = min(0.050, available_space / len(items))

            for item_type, label, val, is_long in items:
                if cur_y < 0.14: break
                
                if item_type == "SECTION":
                    cur_y -= 0.01 
                    ax.text(left, cur_y, label, fontsize=18, color='#9ca3af', fontweight='bold')
                    cur_y -= row_step * 1.0
                elif item_type == "SEP":
                    cur_y -= row_step * 0.2
                    ax.plot([left, 0.92], [cur_y, cur_y], color='#f0f2f5', lw=2)
                    cur_y -= row_step * 0.7
                elif item_type == "ROW":
                    cur_y = self._draw_row(ax, renderer, left, cur_y, label, val, is_long, step=row_step)

            # 底部 Footer
            if self.config.get("plugin", {}).get("show_footer", True):
                footer_base_y = 0.06
                ax.add_patch(patches.Rectangle((0, 0), 1, 0.13, color='white', zorder=5))
                ax.add_patch(patches.Rectangle((left, footer_base_y), 0.84, 0.05, color='#f8fafc', zorder=6))
                ax.plot([left, left], [footer_base_y, footer_base_y + 0.05], color='#2c2c2c', lw=5, zorder=7)
                footer_text = f"Bot for {bot_name} | System Status Dashboard"
                ax.text(left + 0.02, footer_base_y + 0.018, footer_text, 
                        fontsize=13, color='#94a3b8', fontweight='medium', zorder=7)

            buf = BytesIO()
            plt.savefig(buf, format='png', bbox_inches='tight', dpi=140, pad_inches=0.1)
            plt.close(fig)
            return base64.b64encode(buf.getvalue()).decode()
        except Exception as e:
            logger.error(f"绘图错误: {e}")
            return ""


@register_plugin
class SystemInfoPlugin(BasePlugin):
    """系统信息插件 - 获取并展示系统硬件状态"""
    
    plugin_name: str = "system_info_plugin"
    plugin_description: str = "获取系统信息和MaiBot版本信息，并以图片形式展示"
    enable_plugin: bool = True
    python_dependencies: List[PythonDependency] = [
        PythonDependency("psutil"), 
        PythonDependency("matplotlib"),
        PythonDependency("toml"),
    ]
    config_file_name: str = "config.toml"
    dependencies: list[str] = []
    config_schema: dict = {
        "plugin": {
            "enabled": ConfigField(type=bool, default=True, description="是否启用插件"),
            "language": ConfigField(type=str, default="zh-CN", description="默认语言"),
            "theme": ConfigField(type=str, default="light", description="主题"),
            "show_footer": ConfigField(type=bool, default=True, description="是否显示页脚"),
        },
        "display": {
            "cpu": ConfigField(type=bool, default=True, description="显示CPU信息"),
            "memory": ConfigField(type=bool, default=True, description="显示内存信息"),
            "disk": ConfigField(type=bool, default=True, description="显示磁盘信息"),
            "python_version": ConfigField(type=bool, default=True, description="显示Python版本"),
            "bot_version": ConfigField(type=bool, default=True, description="显示Bot版本"),
        },
    }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # 插件加载时自动生成配置
        ConfigGenerator.generate_config()
    
    def get_plugin_components(self) -> List[Tuple[ComponentInfo, Type]]:
        return [(SystemInfoCommand.get_command_info(), SystemInfoCommand)]


# 插件加载时初始化
def _init_plugin():
    """插件初始化函数"""
    try:
        # 确保配置文件存在
        ConfigGenerator.generate_config()
        # 加载翻译文件
        i18n
        logger.info("system_info_plugin 初始化完成")
    except Exception as e:
        logger.error(f"system_info_plugin 初始化失败: {e}")

# 自动执行初始化
_init_plugin()
