# -*- mode: python ; coding: utf-8 -*-

import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

project_root = Path(SPECPATH)
hexhound_root = project_root / 'hexhound'

tui_name = 'hexhound-tui.exe' if sys.platform == 'win32' else 'hexhound-tui'
tui_binary = project_root / 'build' / 'sidecar' / tui_name
if not tui_binary.is_file():
    raise FileNotFoundError(
        f'Missing Go TUI sidecar at {tui_binary}; run `make tui-build` first'
    )
binaries = [(str(tui_binary), 'hexhound/bin')]

datas = []

for md_file in hexhound_root.rglob('skills/**/*.md'):
    rel_path = md_file.relative_to(project_root)
    datas.append((str(md_file), str(rel_path.parent)))

for jinja_file in hexhound_root.rglob('agents/**/*.jinja'):
    rel_path = jinja_file.relative_to(project_root)
    datas.append((str(jinja_file), str(rel_path.parent)))

for xml_file in hexhound_root.rglob('*.xml'):
    rel_path = xml_file.relative_to(project_root)
    datas.append((str(xml_file), str(rel_path.parent)))

# Prebuilt local-viewer SPA (served by `hexhound view`).
viewer_static = hexhound_root / 'interface' / 'viewer' / 'static'
for asset in viewer_static.rglob('*'):
    if asset.is_file():
        rel_path = asset.relative_to(project_root)
        datas.append((str(asset), str(rel_path.parent)))

datas += collect_data_files('tiktoken')
datas += collect_data_files('tiktoken_ext')

datas += collect_data_files('litellm')

datas += collect_data_files('agents', includes=['**/*.md', '**/*.jinja', '**/*.json'])

hiddenimports = [
    # Core dependencies
    'litellm',
    'litellm.llms',
    'litellm.llms.openai',
    'litellm.llms.anthropic',
    'litellm.llms.vertex_ai',
    'litellm.llms.bedrock',
    'litellm.utils',
    'litellm.caching',

    # Rich console
    'rich',
    'rich.console',
    'rich.panel',
    'rich.text',
    'rich.markup',
    'rich.style',
    'rich.align',
    'rich.live',

    # Pydantic
    'pydantic',
    'pydantic.fields',
    'pydantic_core',
    'email_validator',

    # Docker
    'docker',
    'docker.api',
    'docker.models',
    'docker.errors',

    # HTTP/Networking
    'httpx',
    'httpcore',
    'requests',
    'urllib3',
    'certifi',

    # Jinja2 templating
    'jinja2',
    'jinja2.ext',
    'markupsafe',

    # XML parsing
    'xmltodict',
    'defusedxml',
    'defusedxml.ElementTree',

    # Syntax highlighting
    'pygments',
    'pygments.lexers',
    'pygments.styles',
    'pygments.util',

    # Tiktoken (for token counting)
    'tiktoken',
    'tiktoken_ext',
    'tiktoken_ext.openai_public',

    # Tenacity retry
    'tenacity',

    # CVSS scoring
    'cvss',

    # Hexhound modules
    'hexhound',
    'hexhound.interface',
    'hexhound.interface.main',
    'hexhound.interface.cli',
    'hexhound.interface.tui',
    'hexhound.interface.tui.runtime',
    'hexhound.interface.tui.history',
    'hexhound.interface.tui.live_view',
    'hexhound.interface.tui.backend',
    'hexhound.interface.tui.backend.controller',
    'hexhound.interface.tui.backend.messages',
    'hexhound.interface.tui.backend.protocol',
    'hexhound.interface.tui.backend.server',
    'hexhound.interface.utils',
    'hexhound.agents',
    'hexhound.agents.factory',
    'hexhound.agents.prompt',
    'hexhound.config.loader',
    'hexhound.config.settings',
    'hexhound.core',
    'hexhound.core.agents',
    'hexhound.core.execution',
    'hexhound.core.inputs',
    'hexhound.core.paths',
    'hexhound.core.runner',
    'hexhound.core.sessions',
    'hexhound.report',
    'hexhound.report.dedupe',
    'hexhound.report.state',
    'hexhound.report.writer',
    'hexhound.interface.viewer',
    'hexhound.interface.viewer.cli',
    'hexhound.interface.viewer.server',
    'hexhound.interface.viewer.transcript',

    'cryptography',
    'hexhound.runtime',
    'hexhound.runtime.backends',
    'hexhound.runtime.caido_bootstrap',
    'hexhound.runtime.docker_client',
    'hexhound.runtime.session_manager',
    'hexhound.logging',
    'hexhound.tools',
    'hexhound.tools.agents_graph.tools',
    'hexhound.tools.finish.tool',
    'hexhound.tools.notes.tools',
    'hexhound.tools.proxy._calls',
    'hexhound.tools.proxy.tools',
    'hexhound.tools.python.tool',
    'hexhound.tools.reporting.tool',
    'hexhound.tools.thinking.tool',
    'hexhound.tools.todo.tools',
    'hexhound.skills',
]

hiddenimports += collect_submodules('litellm')
hiddenimports += collect_submodules('google.auth')
hiddenimports += collect_submodules('google.oauth2')
hiddenimports += collect_submodules('rich')
hiddenimports += collect_submodules('pydantic')
hiddenimports += collect_submodules('pygments')

excludes = [
    # Sandbox-only packages
    'playwright',
    'playwright.sync_api',
    'playwright.async_api',
    'IPython',
    'ipython',
    'libtmux',
    'pyte',
    'openhands_aci',
    'openhands-aci',
    'numpydoc',

    # Google Cloud / Vertex AI
    'google.cloud',
    'google.cloud.aiplatform',
    'google.api_core',
    'google.protobuf',
    'grpc',
    'grpcio',
    'grpcio_status',

    # Test frameworks
    'pytest',
    'pytest_asyncio',
    'pytest_cov',
    'pytest_mock',

    # Development tools
    'mypy',
    'ruff',
    'black',
    'isort',
    'pylint',
    'pyright',
    'bandit',
    'pre_commit',

    # Unnecessary for runtime
    'tkinter',
    'matplotlib',
    'numpy',
    'pandas',
    'scipy',
    'cv2',
]

a = Analysis(
    ['hexhound/interface/main.py'],
    pathex=[str(project_root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='hexhound',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
