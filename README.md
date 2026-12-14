# H3 Character Swap · 视频换角

用 MiniMax H3 Ref2VA 按参考视频生成完整镜头。客户端在自己的电脑运行，推理使用已部署的 ComfyUI。适合共享 RTX 5090。只处理获得许可的素材，公开发布时说明合成情况。

本版构图与模拟提交测试已通过。新客户端尚未完成服务器实测，首次使用先跑短样。

## 成员快速开始

1. 请维护者私下提供获准使用的 SSH 主机别名、账号和主机指纹，用自己的密钥并核对指纹。让维护者确认服务已启动，仅监听远端回环地址 8188。仓库不授予机器权限。共享 ComfyUI 能看到彼此的输入、历史和输出，仅限互信成员，敏感素材请用隔离实例。
2. 在终端 A 保持隧道运行，替换末尾的别名。不要开放公网端口或共用私钥。

~~~sh
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18188:127.0.0.1:8188 gpu-alias
~~~

3. 在终端 B 进入仓库，使用 Python 3.10+。前两条测试与模板检查无需 GPU。最后一条查询服务，确认队列空闲、显示 Required node classes available。

~~~sh
python -m pip install -r requirements.txt
python -m unittest
python run.py swap.json
python run.py scene.json
python run.py --check
~~~

4. 通看片源，列出每个人首次出场时间、位置、客串和变体，逐一确认换谁、保留谁。模板按单人设计，多人需修改提示词指定位置、衣着和遮挡关系。先选最难的 2.33 秒，准备 56 帧 24 fps 的动作参考。把选用的 JSON 复制到本地 jobs/ 子目录，以下文件放在配置旁。

| 模板 | 输入文件 | 用途 |
|---|---|---|
| swap.json | character.png、motion.mp4 | 角色图和原片动作段，尽量保留原场景 |
| scene.json | character.png、scene.png、clean.mp4 | 角色图、目标空景和纯色底动作段，固定机位原生换景 |

动作段可用 FFmpeg 提取，示例从第 6 秒开始。换景时先用 SAM2 等工具跟踪原人物，在输入端把旧背景换成纯色，保留脸、手指、发丝和原构图，逐帧检查并导出 clean.mp4。分割工具需另备。根据实际场景改提示词，时间从本段零秒算。

~~~sh
ffmpeg -ss 6 -i source.mp4 -vf fps=24 -frames:v 56 -an -pix_fmt yuv420p jobs/motion.mp4
python run.py jobs/swap.json --submit
~~~

换景改用 python run.py jobs/scene.json --submit。只提交选定的一条。提交会上传文件并校验服务端节点，成功后打印任务 ID，在当前目录下载同名 MP4。断线执行 python run.py --resume 任务ID。提交响应丢失时先按打印的上传编号核对历史，避免重复提交。队列检查不加锁，成员之间约好时段，勿清空队列或停止他人服务。上传和结果会留在服务器，按团队约定清理自己的文件。

## 验收与交付

- 默认标准 20 步、res_multistep / beta、24 fps。4:3 用 960×736 居中裁至 960×720，16:9 可改为 1280×736 裁至 1280×720。帧数向上对齐 17k+5，多余尾帧剪掉。原片可变帧率按显示时间戳对齐。
- 先核对人物大小、站位、眨眼、开口、转身、手腕、动作峰值、进出画和接触遮挡。再看窗框漂移、旧景回流、发髻与指缝漏色。短样曾稳定换景但人物变大、张嘴变闭嘴，需两项都通过才批量做。分段保持角色、空景、光向一致，对照接缝。一次只调整一个明确问题，严格保留原像素时另做局部合成。
- 下载的是生成段。剪辑时按原片时间轴取帧、配回原声，默认交付 30 fps。快速手部先比较补帧伪影，避免默认全片插帧。验收 720p 母版后仅超分一次到 1080p。剪辑和超分需另做。

## 服务端要求

已部署的 ComfyUI 需提供 MiniMaxH3ReferenceToVideo、ComfyUI-GGUF 的 CLIPLoaderGGUF、视频读写与标准采样节点，支持 /upload/image 接收 MP4 及 /view 下载。模型文件名见 h3_reference_graph.py 的 MODEL、CLIPLoaderGGUF 和两个 VAELoader。由维护者核验权重和显存。客户端不安装服务、不校验远端权重哈希。

MIT 仅适用于仓库代码和模板。模型、第三方软件与素材依各自许可使用。

