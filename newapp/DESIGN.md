---
name: Cadence
description: 从三屏参考图还原的室内骑行视觉系统。
colors:
  accent: "#e6ff56"
  accent-hover: "#f1ff9d"
  paper: "#efefed"
  screen: "#e1e2df"
  ink: "#151613"
  muted: "#52554d"
  coal: "#232421"
  white: "#fcfdf9"
  photo-text: "#ffffff"
  readout-muted: "#f0f1e9"
  focus-dark: "#303b0b"
typography:
  display:
    fontFamily: 'Outfit, "Avenir Next", sans-serif'
    fontSize: "12.9cqw"
    fontWeight: 390
    lineHeight: 1.04
    letterSpacing: "-.016em"
  headline:
    fontFamily: 'Outfit, "Avenir Next", sans-serif'
    fontSize: "12.92cqw"
    fontWeight: 410
    lineHeight: 1.04
    letterSpacing: "-.014em"
  title:
    fontFamily: 'Outfit, "Avenir Next", sans-serif'
    fontSize: "10.8cqw"
    fontWeight: 430
    lineHeight: 1
    letterSpacing: "-.025em"
  body:
    fontFamily: 'Outfit, "Avenir Next", sans-serif'
    fontSize: "4.5cqw"
    lineHeight: 1.4
  label:
    fontFamily: 'Outfit, "Avenir Next", sans-serif'
    fontSize: "5.05cqw"
    fontWeight: 480
rounded:
  pill: "999px"
  circle: "50%"
  compact: "6cqw"
  ride-panel: "10cqw 10cqw 0 0"
spacing:
  tight-gap: "1cqw"
  control-gap: "2cqw"
components:
  button-accent:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "2.8cqw 5.3cqw"
  button-accent-hover:
    backgroundColor: "{colors.accent-hover}"
  setup-hotspot:
    backgroundColor: "{colors.accent}"
    textColor: "#222710"
    rounded: "{rounded.pill}"
    size: "18.5cqw"
  setup-pager:
    backgroundColor: "#55594e30"
    rounded: "{rounded.pill}"
  setup-next:
    backgroundColor: "{colors.white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    size: "max(18.8cqw, 44px)"
  ride-close:
    backgroundColor: "#36342f69"
    textColor: "{colors.photo-text}"
    rounded: "{rounded.pill}"
    size: "max(18.3cqw, 44px)"
  ride-controls:
    backgroundColor: "#1b1c19f2"
    textColor: "{colors.white}"
    rounded: "{rounded.pill}"
    width: "66.2cqw"
    height: "max(19.5cqw, 48px)"
    padding: ".9cqw 1.2cqw"
  ride-play:
    backgroundColor: "{colors.white}"
    textColor: "#21241e"
    rounded: "{rounded.pill}"
  filter-chip:
    backgroundColor: "#d5d7d2"
    textColor: "{colors.ink}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "0 1.2cqw"
  filter-chip-selected:
    backgroundColor: "{colors.white}"
  view-switch:
    backgroundColor: "#cfd2cd9e"
    rounded: "{rounded.pill}"
  view-switch-selected:
    backgroundColor: "{colors.white}"
    textColor: "{colors.ink}"
  app-dock:
    backgroundColor: "#20211ef5"
    textColor: "{colors.white}"
    rounded: "{rounded.pill}"
    padding: "1cqw 1.2cqw"
  app-dock-current:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.ink}"
  course-card:
    backgroundColor: "#615f55"
    textColor: "{colors.photo-text}"
    rounded: "9.5cqw"
    width: "100%"
    height: "86.6cqw"
  course-card-grid:
    rounded: "{rounded.compact}"
    height: "63cqw"
  course-go:
    backgroundColor: "{colors.accent}"
    textColor: "#252b0e"
    rounded: "{rounded.circle}"
    size: "18.6cqw"
  course-level:
    backgroundColor: "#494a40bc"
    textColor: "{colors.photo-text}"
    rounded: "{rounded.pill}"
    padding: "0 4.6cqw"
  course-duration:
    backgroundColor: "{colors.white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "0 4.6cqw"
  timer-readout:
    textColor: "{colors.photo-text}"
    size: "47.6cqw"
---

# Design System: Cadence

## Overview

**Creative North Star: "灰阶车房里的黄绿信号"**

参考图决定视觉语言。灰白底与煤黑控件让骑手和器材摄影占据主画面；轻字重的大标题和短英文标签保持训练工具的直接感。

清晰的照片交代动作和器材，局部磨砂托住读数与控制。计时区以倒计时为中心，心率与热量分列两侧，并明确标为演示数据。

**Key Characteristics:**

- 低彩灰白底，荧光黄绿标记动作与进度。
- 骑手与器材摄影主导画面，线描图标服务操作。
- 圆形动作键、胶囊控制条、局部磨砂。
- 大标题用轻字重，时间读数用等宽数字。

## Colors

低彩灰阶承担面积，荧光黄绿承担信号；色值以页首令牌为准。

### Primary

- **荧光黄绿（`accent`）**：课程入口、器材热点、完成页主动作与完成标记、当前底栏项，以及计时环和已到达的阶段。
- **浅荧光黄绿（`accent-hover`）**：器材热点与黄绿文字按钮在支持悬停的设备上使用的反馈色。

### Neutral

- **纸面灰（`paper`）、石灰灰（`screen`）**：分别退到桌面外围与浅色屏幕底面。桌面框内另有低彩灰色径向过渡。
- **墨黑（`ink`）、次文字灰（`muted`）、煤黑（`coal`）**：浅底主文字、次文字和深色按钮；底栏与播放控制条使用更深的半透明煤色。
- **近白（`white`）、照片白（`photo-text`）、暖灰白（`readout-muted`）**：近白用于筛选和视图切换的选中面、时长徽标及播放键；纯白用于照片上的主要文字和倒计时；暖灰白用于深底单位与辅助时间。
- **深橄榄（`focus-dark`）**：浅色面和亮色动作面上的键盘焦点轮廓。

### Named Rules

**The Signal Rule.** 黄绿突出主要入口、当前导航和训练进度；普通筛选和视图切换的选中状态仍用近白。

## Typography

**Display Font:** Outfit，回退到 Avenir Next、无衬线字体。  
**Body Font:** 同一字体栈；读数不另换等宽字体，只启用等宽数字。

**Character:** 低字重的大字略收字距，控制标签比大标题更实，紧凑信息靠位置和大小区分。

### Hierarchy

- **Display**：器材准备标题（`12.9cqw`、390、行高 `1.04`）。
- **Headline**：挑战和活动标题（`12.92cqw`、410、行高 `1.04`）。
- **Title**：列表课程名（`10.8cqw`、430、行高 `1`）；双列网格收至 `5.6cqw`。
- **Body**：器材提示正文（`4.5cqw`、行高 `1.4`）。
- **Label**：筛选标签（`5.05cqw`、480）；列表课程徽标更紧（`4.6cqw`、520）。
- **Readout**：计时读数独立放大（`11.1cqw`、440），阶段标签与演示数据说明使用小字，但各有 `12px` 下限。

### Named Rules

**The Readout Rule.** 倒计时、课程时长、两侧指标与下一段时间使用等宽数字，读数变化时不挤动周边内容。

## Layout

- 屏内排版以手机容器宽度（`cqw`）为基准，而非直接用桌面视口宽度。紧邻元件常用 `1cqw` 间隙，筛选、列表和分页常用 `2cqw`；主要操作多设 `44px` 的触控尺寸下限。
- 当前桌面展示（`min-width: 801px`）保留带边框的三屏展台；手机壳为 `1 / 2.17`，器材、挑战、计时从左往右逐级抬高。桌面也能收成单屏。这是参考图的展示方式，不是所有页面的版式约束。
- 较窄视口（`max-width: 800px`）只显示当前屏，默认从挑战开始；隐藏外围工具条，去掉展台和手机壳的边框、圆角及投影。屏宽最多 `470px`，屏高至少 `530px`，优先使用 `100dvh`；顶部和底部读安全区。原生封装不显示仿挖孔。
- 挑战内容在屏内滚动，底栏固定于屏内下方，内容底部留出滚动空间；默认列表，网格为两列。窄屏且高度不超过 `675px` 时，计时环所在列由 `47.6cqw` 缩至 `39cqw`，阶段条与下方间距一起收紧。

## Elevation & Depth

桌面框和设备壳用柔和投影与外部背景分离；屏内主要靠摄影、色调、渐变与局部磨砂分层。课程卡底部以模糊后的照片衔接字幕，计时区由上方骑手图过渡到下方深色模糊底，文字和环形进度位于其上。开启降低透明度偏好时，器材提示、课程字幕和计时读数底改用实色。

### Shadow Vocabulary

- **桌面设备托影**（`0 22px 31px -10px #25271e43, 0 3px 9px #262a1f1c`）：只用于展台上的设备壳，窄屏撤掉。
- **器材提示浮层**（`0 12px 26px #25291a32`）：将打开的提示和器材照片分开。
- **底栏托影**（`0 9px 16px #1d211b37`）：将悬浮底栏与滚动卡片分开。

### Named Rules

**The Local Frost Rule.** 磨砂跟着内容和控件走：用于照片上的局部承托，让摄影主体保留清晰边缘。

## Shapes

圆形图标键和长胶囊（`999px`）是操作轮廓；挑战筛选、徽标、底栏和播放条沿用胶囊。照片随卡片圆角裁切：列表为 `9.5cqw`，网格为 `6cqw`。贴底的计时面板与完成面板只圆上角（`10cqw`）。活动记录用细分隔线组织成行，不为每行加独立卡面。

## Components

### Buttons

- **亮色与近白分工。** 黄绿圆形承载器材热点和课程箭头，黄绿胶囊带短文字和线描箭头；课程箭头不是另一个按钮，整张卡都可点击。器材下一步和计时播放以近白圆键置于控制条内；计时关闭键则是局部暗色磨砂圆键。
- **反馈。** 圆键按下缩至 `.94`，过渡为 `.18s`；课程箭头独立响应卡片的悬停和按下。在支持悬停的设备上，亮色键提亮、近白圆键转为浅灰。键盘轮廓为 `2px`：浅底与亮色面用深橄榄，照片卡、深色栏和深色计时区用内收的黄绿轮廓，亮色或近白键在这些区域仍用深色轮廓。
- **可辨识的状态。** 首阶段的上一段键和器材首步的上一页键降低透明度；播放键按实际状态交换播放、暂停图标。

### Chips

- 筛选胶囊用低彩灰底，选中换近白，文字保持墨黑；列表／网格切换也用近白圆底标记选中项。
- 课程左侧级别用暗色磨砂胶囊托白字；右侧时长用近白胶囊与线描时钟。它们是信息标记，不是筛选按钮。

### Cards / Containers

- **照片卡。** 摄影在上，底部为暗色磨砂字幕；阶段数在课程名上方，黄绿圆箭头在右。列表图层覆盖卡高 `78%`，字幕从底部叠合；两列网格把徽标竖排，收紧标题、箭头和圆角。
- **器材提示面板。** 打开后在照片下方区域叠一块浅色磨砂面（圆角 `8cqw`、模糊 `19px`），放短标题、正文和右侧关闭键。准备步骤切换用照片的取景变化与热点位置变化指示，不更换一套组件。

### Navigation

底栏用深色悬浮胶囊盛放四个线描图标；当前项以黄绿圆键和 `aria-current="page"` 区分，其他项维持白色线描。器材分页是半透明胶囊上的前后圆键和三个点，当前点更亮、更大，最后一步以勾替换向右箭头。

### Timer

上方小胶囊作为分段条：已完成和当前用黄绿，当前段另有细描边，未到达段用半透明灰。中央环的黄绿弧随当前段剩余时间缩短（`.24s` 线性过渡），下接深色播放控制条和半透明的下一段条。阶段文字区分 `Preview`、`Ready` 与 `Paused` 等状态；完成时以贴底面板替换读数与控制。减少动态效果偏好下，实作将过渡缩至 `.001ms`。

## Do's and Don'ts

### Do:

- **Do** 保留真实骑手与器材照片的主体，文字只在需要处加局部遮罩或磨砂。
- **Do** 用清楚的白底／黄绿分工和可见的键盘焦点表示控件状态。
- **Do** 让倒计时稳定可读，并保留心率和热量的演示数据标注。

### Don't:

- **Don't** 把普通筛选的选中底改成黄绿，或把黄绿扩成大面积装饰底。
- **Don't** 把磨砂和阴影铺到整个手机屏面，也不为活动记录逐行加卡片。
- **Don't** 把课程徽标显示成可点击控件，或把演示指标表现成实时传感器数据。
