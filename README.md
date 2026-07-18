# UAV Synthetic Data Factory

面向无人机高空巡检的端到端合成数据 MVP。系统以 ComfyUI 作为图像生成执行器，负责：

1. 根据任务配置采样缺陷类别、位置、尺寸和随机种子；
2. 先生成缺陷 mask 和 YOLO 标注，再调用 ComfyUI 局部重绘；
3. 下载生成图像，保存完整溯源信息；
4. 执行尺寸、文件完整性、标注边界和重复 seed 等基础质量检查；
5. 按任务目录导出 images、labels、masks 和 manifests。

## 给普通使用者：Windows免安装版

从GitHub Actions或Release下载`UAV-Data-Factory-Windows-x64.zip`，解压后双击：

```text
UAV-Data-Factory.exe
```

压缩包中的`README.txt`包含团队成员使用说明。

程序会自动打开 <http://127.0.0.1:8765>。使用RunningHub模式时，不需要安装Python、ComfyUI或显卡环境；只需要网络、RunningHub API Key、自己的Workflow ID和正确的节点绑定。

关闭EXE所在的黑色窗口即可停止程序。生成数据保存在EXE同目录的`data/jobs`。

## 给开发者：源码运行

源码需要 Python 3.10+，应用运行不依赖第三方Python包：

```powershell
py -m app.server
```

浏览器打开 <http://127.0.0.1:8765>。ComfyUI 默认地址为 `http://127.0.0.1:8188`。

## RunningHub工作台模式

页面选择“RunningHub工作台工作流”，填写API Key、工作台URL中的Workflow ID和节点绑定。系统会通过RunningHub V2接口上传mask、提交工作流、轮询任务结果并下载输出。API Key只保留在运行任务的内存中，写入`config.json`时会替换为`***REDACTED***`；页面提交成功后也会清空密钥输入框。

工作流应先在RunningHub工作台保存并成功运行一次。绑定中的节点编号和字段名应来自该工作流导出的API JSON。

## 旧式脚本启动

解压后执行 `启动数据工厂.bat`。如果脚本不能自动找到 Python，可把 ComfyUI 路径传给启动脚本：

```powershell
.\run.ps1 -ComfyPath "D:\ComfyUI_windows_portable"
```

如果使用本地ComfyUI模式，便携版ComfyUI自带的`python_embeded\python.exe`可以直接运行源码。RunningHub模式不需要启动ComfyUI。

## 构建Windows免安装包

```powershell
.\scripts\build_windows.ps1 -Python python
```

输出位于`dist/UAV-Data-Factory-Windows-x64.zip`。GitHub Actions也会在推送到`main`或`master`后自动构建并上传同名Artifact。

在 ComfyUI 中把可用的工作流保存为 **API Format**，然后在页面中导入。绑定表用于告诉系统要动态修改哪些节点输入：

```json
{
  "positive_prompt": {"node": "6", "input": "text"},
  "negative_prompt": {"node": "7", "input": "text"},
  "seed": {"node": "3", "input": "seed"},
  "mask": {"node": "12", "input": "image"}
}
```

`mask` 绑定对应的 ComfyUI 节点应能接收上传后的图片文件名。没有 mask 输入的工作流也可以运行，但这种模式只能生成弱标注数据，系统会在 manifest 中标记。

## 输出结构

```text
data/jobs/<job-id>/
  config.json
  images/
  labels/
  masks/
  manifests/
  job.json
```

每张图像对应一个 YOLO 标签和一个 manifest。manifest 记录 workflow 哈希、seed、提示词、缺陷参数、ComfyUI prompt ID 和质量检查结果。

## 当前边界

- MVP 使用矩形/椭圆 mask；下一阶段可接入设备分割模型，让缺陷只落在合法部件区域。
- 当前质量检查是确定性规则，不替代真实测试集上的训练效果验证。
- 自定义 ComfyUI 节点和模型版本由部署方管理；建议冻结环境并记录模型哈希。
