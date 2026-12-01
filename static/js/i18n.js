/* ─────────────────────────────────────────────
   AI Kinz i18n  —  EN / zh-CN / es
───────────────────────────────────────────── */
const I18N = {

/* ══════════ ENGLISH ══════════ */
en: {
  /* nav */
  'nav.overview':       'Overview',
  'nav.features':       'Features',
  'nav.howitworks':     'How It Works',
  'nav.requirements':   'Requirements',
  'nav.signin':         'Sign In',
  'nav.lang':           'EN',

  /* overview dropdown */
  'dd.why_title':       'Why AI Kinz',
  'dd.about_title':     'About AI Kinz',
  'dd.about_desc':      'A local-first AI studio designed for creators who want full control over their GPU and data.',
  'dd.privacy_title':   'Privacy First',
  'dd.privacy_desc':    'Zero telemetry, zero cloud uploads. Every model runs on your own hardware.',
  'dd.multi_title':     'Multi-User Accounts',
  'dd.multi_desc':      'Each user keeps a separate workspace, settings, and generation history on the same machine.',
  'dd.open_title':      'Fully Open',
  'dd.open_desc':       'Built on open-weight models — CogVideoX, SDXL, Real-ESRGAN. No lock-in, ever.',

  /* features dropdown */
  'dd.feat_title':      'What You Can Do',
  'dd.vid_title':       'AI Image → Video',
  'dd.vid_desc':        'Describe motion in plain English. CogVideoX animates your photo into a fluid 6-second clip.',
  'dd.img_title':       'Text → Image',
  'dd.img_desc':        'Generate with DALL·E 3 (API) or SDXL locally. 512 px to 4 K upscale in one click.',
  'dd.batch_title':     'Batch Video Editor',
  'dd.batch_desc':      'White balance, stabilisation, speed ramp, face blur — process hundreds of files at once.',
  'dd.crop_title':      'Smart Auto-Crop',
  'dd.crop_desc':       'Detect the subject and crop to 9:16, 1:1, or 16:9 perfectly, even on portrait photos.',
  'dd.upscale_title':   'Real-ESRGAN Upscaling',
  'dd.upscale_desc':    '4× super-resolution on any image or video frame. Sharpen, denoise, restore old footage.',
  'dd.kling_title':     'Kling AI Cloud (Optional)',
  'dd.kling_desc':      'Connect your Kling API key and offload generation when your GPU is busy.',

  /* how it works dropdown */
  'dd.start_title':     'Getting Started',
  'dd.s1_title':        'Create an Account',
  'dd.s1_desc':         'Register in seconds — no email verification needed. Everything stays on your local device.',
  'dd.s2_title':        'Upload Your Media',
  'dd.s2_desc':         'Drag & drop photos or videos into the editor. Supports JPG, PNG, MP4, MOV, and more.',
  'dd.s3_title':        'Describe & Generate',
  'dd.s3_desc':         'Type what you want — "camera slowly zooms in while petals fall" — and hit Generate.',
  'dd.s4_title':        'Export & Share',
  'dd.s4_desc':         'Download your clip as MP4 or GIF. No watermarks, no subscriptions, no limits.',

  /* requirements dropdown */
  'dd.req_title':       'Minimum System Specs',
  'dd.gpu_title':       'Graphics Card',
  'dd.gpu_desc':        'NVIDIA RTX 3060 or newer with 8 GB+ VRAM for CogVideoX. RTX 4080 / 5070 Ti recommended.',
  'dd.ram_title':       'System RAM',
  'dd.ram_desc':        '16 GB minimum, 32 GB recommended for large batch operations and model caching.',
  'dd.store_title':     'Storage',
  'dd.store_desc':      '~30 GB free for AI model weights (CogVideoX 5B + SDXL). SSD strongly recommended.',
  'dd.os_title':        'OS & Runtime',
  'dd.os_desc':         'Windows 10/11 or Linux. Python 3.10+, PyTorch 2.1+, CUDA 12.x.',

  /* hero */
  'hero.badge':         'Powered by CogVideoX 5B · SDXL · Real-ESRGAN',
  'hero.line1':         'Create. Edit.',
  'hero.line2':         'Animate',
  'hero.line3':         'with',
  'hero.line4':         'AI.',
  'hero.sub':           'A professional-grade video & image studio that runs entirely on your GPU. No cloud fees, no subscriptions, no data leaves your machine.',
  'hero.btn_signin':    'Sign In to Studio',
  'hero.btn_register':  'Create Free Account',
  'stat.params':        'CogVideoX Parameters',
  'stat.upscale':       'Real-ESRGAN Upscale',
  'stat.cloud':         'Data Sent to Cloud',
  'stat.gen':           'Generations, No Limits',

  /* capabilities section */
  'cap.label':          'Core Capabilities',
  'cap.title':          'Everything you need to bring ideas to life',
  'cap.sub':            'From a single photo to a cinematic short clip — AI Kinz handles the full creative pipeline locally on your machine.',
  'cap.vid_h':          'Motion-Aware Video Generation',
  'cap.vid_p':          'Describe the camera movement, subject action, and atmosphere in plain language. CogVideoX 5B renders a smooth, coherent 6-second clip.',
  'cap.img_h':          'AI Image Generation',
  'cap.img_p':          'Generate photorealistic or stylised images from a text prompt using SDXL on your GPU or DALL·E 3 via OpenAI.',
  'cap.batch_h':        'Batch Video Processing',
  'cap.batch_p':        'Apply colour grading, white balance, stabilisation, face blur, and watermarks to hundreds of files at once.',
  'cap.sr_h':           '4× Super-Resolution',
  'cap.sr_p':           'Upscale any image or video using Real-ESRGAN. Remove artefacts, sharpen edges, and restore old footage.',
  'cap.crop_h':         'Smart Auto-Crop',
  'cap.crop_p':         'Subject-aware cropping detects faces and objects before reframing to 9:16, 1:1, or 16:9.',
  'cap.cloud_h':        'Kling AI Cloud Fallback',
  'cap.cloud_p':        'When your GPU is occupied, route generation to Kling AI with your own API key. No mandatory subscription.',
  'tag.local':          'Runs Locally',
  'tag.cloud':          'Optional Cloud',
  'tag.local_or_api':   'Local or API',
  'tag.ai':             'AI-Powered',

  /* workflow section */
  'wf.label':           'Workflow',
  'wf.title':           'Go from idea to video in four steps',
  'wf.sub':             'No complex pipeline setup. AI Kinz handles model downloads, VRAM allocation, and export automatically.',
  'wf.s1_h':            'Upload Your Media',
  'wf.s1_p':            'Drag photos or videos into the editor. Supports JPG, PNG, WEBP, MP4, MOV, and MKV.',
  'wf.s2_h':            'Write a Motion Prompt',
  'wf.s2_p':            'Describe what you want in plain English — "slow drone push-in over a misty mountain at dawn."',
  'wf.s3_h':            'Hit Generate',
  'wf.s3_p':            'Watch real-time progress as CogVideoX renders your clip. Pause or cancel anytime.',
  'wf.s4_h':            'Export & Share',
  'wf.s4_p':            'Download as MP4 or GIF in your chosen resolution. No watermarks, no hidden fees.',

  /* specs section */
  'req.label':          'System Requirements',
  'req.title':          'What you need to run AI Kinz',
  'req.sub':            'Built to run on consumer hardware. An NVIDIA RTX card is recommended for local AI generation.',
  'req.gpu_h':          'Graphics Card',
  'req.gpu_p':          'NVIDIA RTX 3060 or newer with 8 GB+ VRAM for CogVideoX. RTX 4080 / 5070 Ti recommended for 25-step generation under 4 minutes.',
  'req.ram_h':          'System RAM',
  'req.ram_p':          '16 GB minimum for basic editing. 32 GB recommended when running SDXL and CogVideoX simultaneously.',
  'req.store_h':        'Storage',
  'req.store_p':        '~30 GB for model weights (auto-downloaded on first use). SSD strongly recommended.',
  'req.os_h':           'Operating System',
  'req.os_p':           'Windows 10 / 11 (64-bit) or Ubuntu 22.04+. Python 3.10+, PyTorch 2.1+, CUDA 12.x.',
  'req.net_h':          'Internet (Optional)',
  'req.net_p':          'Only needed for first-time model downloads (~30 GB) and Kling AI cloud generation.',
  'req.priv_h':         'Privacy & Security',
  'req.priv_p':         'No account registration with external services. User data stored in a local SQLite database.',

  /* privacy banner */
  'priv.title':         'Your GPU. Your Data. Your Studio.',
  'priv.sub':           'AI Kinz is built on the principle that creative AI should be powerful and private. No analytics, no cloud processing, no subscriptions.',
  'priv.pill1':         'Zero Data Collection',
  'priv.pill2':         'Works Fully Offline',
  'priv.pill3':         'Open-Weight Models',
  'priv.pill4':         'Your Keys, Your Control',
  'priv.btn':           'Sign In & Start Creating',

  /* footer */
  'footer.built':       'Built with CogVideoX · SDXL · Real-ESRGAN · Flask · Bootstrap 5',

  /* login modal */
  'modal.title':        'Welcome back',
  'modal.sub':          'Sign in to access your AI studio',
  'modal.id_label':     'Username or Email',
  'modal.id_ph':        'Enter your username or email',
  'modal.pw_label':     'Password',
  'modal.pw_ph':        'Enter your password',
  'modal.remember':     'Remember me',
  'modal.forgot':       'Forgot password?',
  'modal.btn':          'Sign In',
  'modal.or':           'or',
  'modal.no_account':   "Don't have an account?",
  'modal.create':       'Create one free →',

  /* register page */
  'reg.title':          'Create your account',
  'reg.sub':            'Join and start creating with AI-powered tools',
  'reg.user_label':     'Username',
  'reg.user_ph':        'Choose a username',
  'reg.email_label':    'Email Address',
  'reg.email_ph':       'Enter your email',
  'reg.pw_label':       'Password',
  'reg.pw_ph':          'Create a password (min 6 chars)',
  'reg.confirm_label':  'Confirm Password',
  'reg.confirm_ph':     'Repeat your password',
  'reg.btn':            'Create Account',
  'reg.terms':          'By creating an account you agree that your data is stored locally on this device only.',
  'reg.have_account':   'Already have an account?',
  'reg.signin':         'Sign in',

  /* forgot password page */
  'fp.title':           'Forgot your password?',
  'fp.sub':             "Enter the email address linked to your account and we'll send you a reset link.",
  'fp.email_label':     'Email Address',
  'fp.email_ph':        'Enter your email address',
  'fp.btn':             'Send Reset Link',
  'fp.remember':        'Remember your password?',
  'fp.signin':          'Sign in',
  'fp.sent_title':      'Check your email',
  'fp.sent_sub':        'If that address is registered, a reset link has been sent. Check your inbox and follow the instructions.',
  'fp.sent_msg':        'Reset instructions sent. You can close this page.',
  'fp.back':            'Back to Sign In',
},

/* ══════════ SIMPLIFIED CHINESE ══════════ */
'zh-CN': {
  /* nav */
  'nav.overview':       '概览',
  'nav.features':       '功能',
  'nav.howitworks':     '使用方法',
  'nav.requirements':   '系统要求',
  'nav.signin':         '登录',
  'nav.lang':           '中文',

  /* overview dropdown */
  'dd.why_title':       '为什么选择 AI Kinz',
  'dd.about_title':     '关于 AI Kinz',
  'dd.about_desc':      '一款本地优先的 AI 创意工作室，专为希望完全掌控 GPU 和数据的创作者打造。',
  'dd.privacy_title':   '隐私优先',
  'dd.privacy_desc':    '零遥测，零云端上传。所有模型均在您自己的硬件上本地运行。',
  'dd.multi_title':     '多用户账户',
  'dd.multi_desc':      '每位用户在同一台机器上拥有独立的工作区、设置和生成历史记录。',
  'dd.open_title':      '完全开放',
  'dd.open_desc':       '基于开放权重模型构建——CogVideoX、SDXL、Real-ESRGAN，永不锁定。',

  /* features dropdown */
  'dd.feat_title':      '功能一览',
  'dd.vid_title':       'AI 图像转视频',
  'dd.vid_desc':        '用自然语言描述动态效果，CogVideoX 将您的照片渲染成流畅的 6 秒短片。',
  'dd.img_title':       '文字转图像',
  'dd.img_desc':        '本地使用 SDXL 或通过 OpenAI API 使用 DALL·E 3 生成图像，支持一键 4K 超分辨率。',
  'dd.batch_title':     '批量视频编辑',
  'dd.batch_desc':      '白平衡、防抖、变速、人脸模糊、水印——一键批量处理数百个文件。',
  'dd.crop_title':      '智能自动裁剪',
  'dd.crop_desc':       '检测主体后自动裁剪为 9:16、1:1 或 16:9，竖版照片同样完美适配。',
  'dd.upscale_title':   'Real-ESRGAN 超分辨率',
  'dd.upscale_desc':    '对任意图像或视频帧进行 4 倍超分辨率处理，去噪、锐化、修复旧素材。',
  'dd.kling_title':     'Kling AI 云端（可选）',
  'dd.kling_desc':      '在 GPU 繁忙时，使用您自己的 API 密钥将生成任务转发至 Kling AI 云端。',

  /* how it works dropdown */
  'dd.start_title':     '快速开始',
  'dd.s1_title':        '创建账户',
  'dd.s1_desc':         '秒速注册，无需邮箱验证，所有数据保留在本地设备上。',
  'dd.s2_title':        '上传媒体文件',
  'dd.s2_desc':         '将照片或视频拖入编辑器，支持 JPG、PNG、MP4、MOV 等格式。',
  'dd.s3_title':        '描述并生成',
  'dd.s3_desc':         '输入您想要的效果——"花瓣飘落时镜头缓缓推进"——点击生成即可。',
  'dd.s4_title':        '导出与分享',
  'dd.s4_desc':         '以 MP4 或 GIF 格式下载，无水印，无订阅，无限制。',

  /* requirements dropdown */
  'dd.req_title':       '最低系统配置',
  'dd.gpu_title':       '显卡',
  'dd.gpu_desc':        'NVIDIA RTX 3060 或更新型号，CogVideoX 需要 8 GB+ 显存，推荐 RTX 4080 / 5070 Ti。',
  'dd.ram_title':       '系统内存',
  'dd.ram_desc':        '最低 16 GB，大批量操作和模型缓存建议 32 GB。',
  'dd.store_title':     '存储空间',
  'dd.store_desc':      'AI 模型权重约需 30 GB（CogVideoX 5B + SDXL），强烈建议使用固态硬盘。',
  'dd.os_title':        '操作系统与运行环境',
  'dd.os_desc':         'Windows 10/11 或 Linux，Python 3.10+、PyTorch 2.1+、CUDA 12.x。',

  /* hero */
  'hero.badge':         '由 CogVideoX 5B · SDXL · Real-ESRGAN 驱动',
  'hero.line1':         '创作。编辑。',
  'hero.line2':         'AI',
  'hero.line3':         '驱动',
  'hero.line4':         '动画。',
  'hero.sub':           '专业级视频与图像工作室，完全在本地 GPU 上运行。无云端费用，无订阅，数据永不离开您的设备。',
  'hero.btn_signin':    '登录工作室',
  'hero.btn_register':  '免费注册账户',
  'stat.params':        'CogVideoX 参数量',
  'stat.upscale':       'Real-ESRGAN 超分倍率',
  'stat.cloud':         '数据上传云端',
  'stat.gen':           '无限次生成',

  /* capabilities section */
  'cap.label':          '核心功能',
  'cap.title':          '一站式满足您的创作需求',
  'cap.sub':            '从一张照片到院线级短片，AI Kinz 在本地完整处理整个创作流程。',
  'cap.vid_h':          '动态感知视频生成',
  'cap.vid_p':          '用自然语言描述镜头运动、主体动作和画面氛围，CogVideoX 5B 渲染流畅连贯的 6 秒短片。',
  'cap.img_h':          'AI 图像生成',
  'cap.img_p':          '通过 GPU 本地运行 SDXL 或调用 OpenAI 的 DALL·E 3，从文字提示生成写实或艺术风格图像。',
  'cap.batch_h':        '批量视频处理',
  'cap.batch_p':        '一键对数百个文件应用调色、白平衡、防抖、人脸模糊和水印等操作。',
  'cap.sr_h':           '4倍超分辨率',
  'cap.sr_p':           '使用 Real-ESRGAN 对任意图像或视频进行超分处理，去除压缩伪影，锐化边缘，修复旧素材。',
  'cap.crop_h':         '智能自动裁剪',
  'cap.crop_p':         '主体感知裁剪可在重构画幅前检测人脸和关键对象，完美适配 9:16、1:1 或 16:9。',
  'cap.cloud_h':        'Kling AI 云端备用',
  'cap.cloud_p':        '当 GPU 繁忙时，使用您自己的 API 密钥无缝切换至 Kling AI 云端，按需付费，无强制订阅。',
  'tag.local':          '本地运行',
  'tag.cloud':          '可选云端',
  'tag.local_or_api':   '本地或 API',
  'tag.ai':             'AI 驱动',

  /* workflow section */
  'wf.label':           '使用流程',
  'wf.title':           '四步从创意到成片',
  'wf.sub':             '无需复杂的流程配置，AI Kinz 自动处理模型下载、显存分配和导出。',
  'wf.s1_h':            '上传媒体文件',
  'wf.s1_p':            '将照片或视频拖入编辑器，支持 JPG、PNG、WEBP、MP4、MOV 和 MKV。',
  'wf.s2_h':            '编写动态提示词',
  'wf.s2_p':            '用自然语言描述您的想法——"黎明时分无人机缓缓推进，覆盖薄雾山峦"。',
  'wf.s3_h':            '点击生成',
  'wf.s3_p':            '实时观看 CogVideoX 渲染进度，随时暂停或取消。',
  'wf.s4_h':            '导出与分享',
  'wf.s4_p':            '以您选择的分辨率下载 MP4 或 GIF，无水印，无隐藏费用。',

  /* specs section */
  'req.label':          '系统要求',
  'req.title':          '运行 AI Kinz 所需配置',
  'req.sub':            '专为消费级硬件设计，本地 AI 生成推荐使用 NVIDIA RTX 显卡。',
  'req.gpu_h':          '显卡',
  'req.gpu_p':          'NVIDIA RTX 3060 或更新型号，CogVideoX 需要 8 GB+ 显存，推荐 RTX 4080 / 5070 Ti 以在 4 分钟内完成 25 步生成。',
  'req.ram_h':          '系统内存',
  'req.ram_p':          '基础编辑最低 16 GB，同时运行 SDXL 和 CogVideoX 建议 32 GB。',
  'req.store_h':        '存储空间',
  'req.store_p':        '模型权重约需 30 GB（首次使用时自动下载），强烈建议使用固态硬盘。',
  'req.os_h':           '操作系统',
  'req.os_p':           'Windows 10/11（64 位）或 Ubuntu 22.04+，Python 3.10+、PyTorch 2.1+、CUDA 12.x。',
  'req.net_h':          '网络（可选）',
  'req.net_p':          '仅首次下载模型（约 30 GB）和使用 Kling AI 云端生成时需要网络连接。',
  'req.priv_h':         '隐私与安全',
  'req.priv_p':         '无需向外部服务注册账户，用户数据仅存储在本机 SQLite 数据库中。',

  /* privacy banner */
  'priv.title':         '您的 GPU。您的数据。您的工作室。',
  'priv.sub':           'AI Kinz 秉持创意 AI 应当强大且私密的理念，无数据分析，无云端处理，无订阅费用。',
  'priv.pill1':         '零数据收集',
  'priv.pill2':         '完全离线可用',
  'priv.pill3':         '开放权重模型',
  'priv.pill4':         '密钥由您掌控',
  'priv.btn':           '登录并开始创作',

  /* footer */
  'footer.built':       '基于 CogVideoX · SDXL · Real-ESRGAN · Flask · Bootstrap 5 构建',

  /* login modal */
  'modal.title':        '欢迎回来',
  'modal.sub':          '登录以访问您的 AI 工作室',
  'modal.id_label':     '用户名或邮箱',
  'modal.id_ph':        '请输入用户名或邮箱',
  'modal.pw_label':     '密码',
  'modal.pw_ph':        '请输入密码',
  'modal.remember':     '记住我',
  'modal.forgot':       '忘记密码？',
  'modal.btn':          '登录',
  'modal.or':           '或',
  'modal.no_account':   '还没有账户？',
  'modal.create':       '免费注册 →',

  /* register page */
  'reg.title':          '创建账户',
  'reg.sub':            '加入并开始使用 AI 驱动工具进行创作',
  'reg.user_label':     '用户名',
  'reg.user_ph':        '请设置用户名',
  'reg.email_label':    '邮箱地址',
  'reg.email_ph':       '请输入邮箱',
  'reg.pw_label':       '密码',
  'reg.pw_ph':          '请设置密码（至少 6 位）',
  'reg.confirm_label':  '确认密码',
  'reg.confirm_ph':     '请再次输入密码',
  'reg.btn':            '创建账户',
  'reg.terms':          '创建账户即表示您同意您的数据仅存储在本设备上。',
  'reg.have_account':   '已有账户？',
  'reg.signin':         '立即登录',

  /* forgot password page */
  'fp.title':           '忘记密码？',
  'fp.sub':             '输入与账户绑定的邮箱地址，我们将向您发送重置链接。',
  'fp.email_label':     '邮箱地址',
  'fp.email_ph':        '请输入邮箱地址',
  'fp.btn':             '发送重置链接',
  'fp.remember':        '想起密码了？',
  'fp.signin':          '立即登录',
  'fp.sent_title':      '请查收邮件',
  'fp.sent_sub':        '如果该地址已注册，重置链接已发送至您的邮箱，请查收并按说明操作。',
  'fp.sent_msg':        '重置说明已发送，您可以关闭此页面。',
  'fp.back':            '返回登录',
},

/* ══════════ ESPAÑOL ══════════ */
es: {
  /* nav */
  'nav.overview':       'Descripción',
  'nav.features':       'Funciones',
  'nav.howitworks':     'Cómo Funciona',
  'nav.requirements':   'Requisitos',
  'nav.signin':         'Iniciar Sesión',
  'nav.lang':           'ES',

  /* overview dropdown */
  'dd.why_title':       'Por qué AI Kinz',
  'dd.about_title':     'Acerca de AI Kinz',
  'dd.about_desc':      'Un estudio de IA local diseñado para creadores que desean control total sobre su GPU y sus datos.',
  'dd.privacy_title':   'Privacidad ante todo',
  'dd.privacy_desc':    'Sin telemetría, sin subidas a la nube. Cada modelo se ejecuta en tu propio hardware.',
  'dd.multi_title':     'Cuentas multiusuario',
  'dd.multi_desc':      'Cada usuario mantiene un espacio de trabajo, configuración e historial de generación independientes.',
  'dd.open_title':      'Completamente abierto',
  'dd.open_desc':       'Construido sobre modelos de pesos abiertos — CogVideoX, SDXL, Real-ESRGAN. Sin ataduras.',

  /* features dropdown */
  'dd.feat_title':      'Lo que puedes hacer',
  'dd.vid_title':       'IA: Imagen → Vídeo',
  'dd.vid_desc':        'Describe el movimiento en lenguaje natural. CogVideoX convierte tu foto en un clip fluido de 6 segundos.',
  'dd.img_title':       'Texto → Imagen',
  'dd.img_desc':        'Genera con DALL·E 3 (API) o SDXL localmente. Escala de 512 px a 4 K con un clic.',
  'dd.batch_title':     'Editor de vídeo por lotes',
  'dd.batch_desc':      'Balance de blancos, estabilización, rampa de velocidad, difuminado facial — procesa cientos de archivos a la vez.',
  'dd.crop_title':      'Recorte automático inteligente',
  'dd.crop_desc':       'Detecta el sujeto y recorta a 9:16, 1:1 o 16:9 perfectamente, incluso en fotos verticales.',
  'dd.upscale_title':   'Superresolución Real-ESRGAN',
  'dd.upscale_desc':    'Mejora 4× cualquier imagen o fotograma. Elimina artefactos, afila bordes y restaura metraje antiguo.',
  'dd.kling_title':     'Kling AI en la nube (opcional)',
  'dd.kling_desc':      'Conecta tu clave API de Kling y delega la generación cuando tu GPU esté ocupada.',

  /* how it works dropdown */
  'dd.start_title':     'Primeros pasos',
  'dd.s1_title':        'Crear una cuenta',
  'dd.s1_desc':         'Regístrate en segundos — sin verificación de correo. Todo se queda en tu dispositivo.',
  'dd.s2_title':        'Sube tu contenido',
  'dd.s2_desc':         'Arrastra fotos o vídeos al editor. Compatible con JPG, PNG, MP4, MOV y más.',
  'dd.s3_title':        'Describe y genera',
  'dd.s3_desc':         'Escribe lo que quieres — "la cámara se acerca lentamente mientras caen pétalos" — y pulsa Generar.',
  'dd.s4_title':        'Exporta y comparte',
  'dd.s4_desc':         'Descarga el clip como MP4 o GIF. Sin marcas de agua, sin suscripciones, sin límites.',

  /* requirements dropdown */
  'dd.req_title':       'Especificaciones mínimas',
  'dd.gpu_title':       'Tarjeta gráfica',
  'dd.gpu_desc':        'NVIDIA RTX 3060 o superior con 8 GB+ de VRAM para CogVideoX. Se recomienda RTX 4080 / 5070 Ti.',
  'dd.ram_title':       'RAM del sistema',
  'dd.ram_desc':        'Mínimo 16 GB, 32 GB recomendado para operaciones por lotes grandes y caché de modelos.',
  'dd.store_title':     'Almacenamiento',
  'dd.store_desc':      '~30 GB libres para los pesos de los modelos de IA (CogVideoX 5B + SDXL). Se recomienda SSD.',
  'dd.os_title':        'SO y entorno de ejecución',
  'dd.os_desc':         'Windows 10/11 o Linux. Python 3.10+, PyTorch 2.1+, CUDA 12.x.',

  /* hero */
  'hero.badge':         'Impulsado por CogVideoX 5B · SDXL · Real-ESRGAN',
  'hero.line1':         'Crea. Edita.',
  'hero.line2':         'Anima',
  'hero.line3':         'con',
  'hero.line4':         'IA.',
  'hero.sub':           'Un estudio profesional de vídeo e imagen que funciona completamente en tu GPU. Sin tarifas en la nube, sin suscripciones, sin que tus datos salgan de tu máquina.',
  'hero.btn_signin':    'Acceder al Estudio',
  'hero.btn_register':  'Crear Cuenta Gratis',
  'stat.params':        'Parámetros de CogVideoX',
  'stat.upscale':       'Escala Real-ESRGAN',
  'stat.cloud':         'Datos enviados a la nube',
  'stat.gen':           'Generaciones sin límite',

  /* capabilities section */
  'cap.label':          'Capacidades principales',
  'cap.title':          'Todo lo que necesitas para dar vida a tus ideas',
  'cap.sub':            'Desde una sola foto hasta un cortometraje cinematográfico — AI Kinz gestiona todo el flujo creativo en tu máquina.',
  'cap.vid_h':          'Generación de vídeo con IA',
  'cap.vid_p':          'Describe el movimiento de cámara, la acción del sujeto y el ambiente en lenguaje natural. CogVideoX 5B renderiza un clip fluido y coherente de 6 segundos.',
  'cap.img_h':          'Generación de imágenes con IA',
  'cap.img_p':          'Genera imágenes fotorrealistas o estilizadas a partir de texto usando SDXL en tu GPU o DALL·E 3 vía OpenAI.',
  'cap.batch_h':        'Procesamiento por lotes de vídeo',
  'cap.batch_p':        'Aplica corrección de color, balance de blancos, estabilización, difuminado facial y marcas de agua a cientos de archivos.',
  'cap.sr_h':           'Superresolución 4×',
  'cap.sr_p':           'Mejora cualquier imagen o vídeo con Real-ESRGAN. Elimina artefactos, afila bordes y restaura metraje antiguo.',
  'cap.crop_h':         'Recorte automático inteligente',
  'cap.crop_p':         'El recorte con reconocimiento de sujeto detecta rostros y objetos antes de reencuadrar a 9:16, 1:1 o 16:9.',
  'cap.cloud_h':        'Respaldo en la nube con Kling AI',
  'cap.cloud_p':        'Cuando tu GPU esté ocupada, redirige la generación a Kling AI con tu propia clave API. Sin suscripción obligatoria.',
  'tag.local':          'Ejecución local',
  'tag.cloud':          'Nube opcional',
  'tag.local_or_api':   'Local o API',
  'tag.ai':             'Impulsado por IA',

  /* workflow section */
  'wf.label':           'Flujo de trabajo',
  'wf.title':           'De la idea al vídeo en cuatro pasos',
  'wf.sub':             'Sin configuración de pipeline compleja. AI Kinz gestiona automáticamente las descargas de modelos, la asignación de VRAM y la exportación.',
  'wf.s1_h':            'Sube tu contenido',
  'wf.s1_p':            'Arrastra fotos o vídeos al editor. Compatible con JPG, PNG, WEBP, MP4, MOV y MKV.',
  'wf.s2_h':            'Escribe un prompt de movimiento',
  'wf.s2_p':            'Describe lo que quieres en español natural — "un dron avanza lentamente sobre una montaña brumosa al amanecer".',
  'wf.s3_h':            'Pulsa Generar',
  'wf.s3_p':            'Observa el progreso en tiempo real mientras CogVideoX renderiza tu clip. Pausa o cancela cuando quieras.',
  'wf.s4_h':            'Exporta y comparte',
  'wf.s4_p':            'Descarga como MP4 o GIF en la resolución que elijas. Sin marcas de agua, sin tarifas ocultas.',

  /* specs section */
  'req.label':          'Requisitos del sistema',
  'req.title':          'Lo que necesitas para ejecutar AI Kinz',
  'req.sub':            'Diseñado para hardware de consumo. Se recomienda una tarjeta NVIDIA RTX para la generación local de IA.',
  'req.gpu_h':          'Tarjeta gráfica',
  'req.gpu_p':          'NVIDIA RTX 3060 o superior con 8 GB+ de VRAM para CogVideoX. RTX 4080 / 5070 Ti recomendada para generación de 25 pasos en menos de 4 minutos.',
  'req.ram_h':          'RAM del sistema',
  'req.ram_p':          'Mínimo 16 GB para edición básica. 32 GB recomendado al ejecutar SDXL y CogVideoX simultáneamente.',
  'req.store_h':        'Almacenamiento',
  'req.store_p':        '~30 GB para pesos de modelos (descarga automática en el primer uso). SSD muy recomendado.',
  'req.os_h':           'Sistema operativo',
  'req.os_p':           'Windows 10 / 11 (64 bits) o Ubuntu 22.04+. Python 3.10+, PyTorch 2.1+, CUDA 12.x.',
  'req.net_h':          'Internet (opcional)',
  'req.net_p':          'Solo necesario para la primera descarga de modelos (~30 GB) y la generación en la nube con Kling AI.',
  'req.priv_h':         'Privacidad y seguridad',
  'req.priv_p':         'Sin registro en servicios externos. Los datos del usuario se almacenan en una base de datos SQLite local.',

  /* privacy banner */
  'priv.title':         'Tu GPU. Tus datos. Tu estudio.',
  'priv.sub':           'AI Kinz se basa en el principio de que la IA creativa debe ser potente y privada. Sin análisis, sin procesamiento en la nube, sin suscripciones.',
  'priv.pill1':         'Cero recopilación de datos',
  'priv.pill2':         'Funciona sin conexión',
  'priv.pill3':         'Modelos de pesos abiertos',
  'priv.pill4':         'Tus claves, tu control',
  'priv.btn':           'Iniciar sesión y empezar a crear',

  /* footer */
  'footer.built':       'Construido con CogVideoX · SDXL · Real-ESRGAN · Flask · Bootstrap 5',

  /* login modal */
  'modal.title':        'Bienvenido de nuevo',
  'modal.sub':          'Inicia sesión para acceder a tu estudio de IA',
  'modal.id_label':     'Usuario o correo electrónico',
  'modal.id_ph':        'Introduce tu usuario o correo',
  'modal.pw_label':     'Contraseña',
  'modal.pw_ph':        'Introduce tu contraseña',
  'modal.remember':     'Recordarme',
  'modal.forgot':       '¿Olvidaste tu contraseña?',
  'modal.btn':          'Iniciar Sesión',
  'modal.or':           'o',
  'modal.no_account':   '¿No tienes cuenta?',
  'modal.create':       'Créala gratis →',

  /* register page */
  'reg.title':          'Crea tu cuenta',
  'reg.sub':            'Únete y empieza a crear con herramientas impulsadas por IA',
  'reg.user_label':     'Nombre de usuario',
  'reg.user_ph':        'Elige un nombre de usuario',
  'reg.email_label':    'Correo electrónico',
  'reg.email_ph':       'Introduce tu correo',
  'reg.pw_label':       'Contraseña',
  'reg.pw_ph':          'Crea una contraseña (mín. 6 caracteres)',
  'reg.confirm_label':  'Confirmar contraseña',
  'reg.confirm_ph':     'Repite tu contraseña',
  'reg.btn':            'Crear cuenta',
  'reg.terms':          'Al crear una cuenta aceptas que tus datos se almacenan únicamente en este dispositivo.',
  'reg.have_account':   '¿Ya tienes cuenta?',
  'reg.signin':         'Iniciar sesión',

  /* forgot password page */
  'fp.title':           '¿Olvidaste tu contraseña?',
  'fp.sub':             'Introduce el correo electrónico asociado a tu cuenta y te enviaremos un enlace de restablecimiento.',
  'fp.email_label':     'Correo electrónico',
  'fp.email_ph':        'Introduce tu correo electrónico',
  'fp.btn':             'Enviar enlace de restablecimiento',
  'fp.remember':        '¿Recuerdas tu contraseña?',
  'fp.signin':          'Iniciar sesión',
  'fp.sent_title':      'Revisa tu correo',
  'fp.sent_sub':        'Si esa dirección está registrada, se ha enviado un enlace de restablecimiento. Revisa tu bandeja de entrada.',
  'fp.sent_msg':        'Instrucciones enviadas. Puedes cerrar esta página.',
  'fp.back':            'Volver a iniciar sesión',
},
};

/* ─────────────────────────────────────────────
   Engine
───────────────────────────────────────────── */
const LANG_NAMES = {
  en:    'English',
  'zh-CN': '简体中文',
  es:    'Español',
};

function getLang() {
  return localStorage.getItem('aikinz_lang') || 'en';
}

function setLang(code) {
  localStorage.setItem('aikinz_lang', code);
  applyLang(code);
  updateLangUI(code);
}

function t(key) {
  const lang = getLang();
  return (I18N[lang] && I18N[lang][key]) || (I18N['en'][key]) || key;
}

function applyLang(code) {
  const dict = I18N[code] || I18N['en'];

  /* text content */
  document.querySelectorAll('[data-i18n]').forEach(el => {
    const key = el.getAttribute('data-i18n');
    if (dict[key] !== undefined) el.textContent = dict[key];
  });

  /* placeholder attributes */
  document.querySelectorAll('[data-i18n-ph]').forEach(el => {
    const key = el.getAttribute('data-i18n-ph');
    if (dict[key] !== undefined) el.placeholder = dict[key];
  });
}

function updateLangUI(code) {
  /* update current-language button label */
  document.querySelectorAll('.lang-current').forEach(el => {
    el.textContent = LANG_NAMES[code] || code.toUpperCase();
  });
  /* tick active item */
  document.querySelectorAll('.lang-opt').forEach(el => {
    el.classList.toggle('lang-active', el.dataset.lang === code);
  });
}

/* Auto-apply on page load */
document.addEventListener('DOMContentLoaded', () => {
  const code = getLang();
  applyLang(code);
  updateLangUI(code);
});
