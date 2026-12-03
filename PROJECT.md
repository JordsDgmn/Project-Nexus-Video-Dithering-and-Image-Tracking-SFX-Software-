# PROJECT NEXUS

Project Nexus is a Windows desktop app for image and object tracking in local video. Drop in a clip, tell Nexus what to follow, and watch the track before exporting it. Run offline on the target laptop, with no terminal commands in the normal workflow. Effects such as dither are optional tools that can use tracking data.

## Current state

- `track.py` runs a CPU-based OpenCV CSRT tracker and writes one CSV row per decoded frame. The CLI takes a rectangle on the first frame and records a box or a lost status. A short synthetic translation clip and simulated loss have been exercised. Accuracy and speed on representative real footage are still unmeasured.
- `nexus_app.py` and the packaged Windows executable provide drag-and-drop loading and MP4 export for whole-frame dither. The separate Project Nexus Tracking executable uses the shared CSRT core. It opens a video, accepts one on-screen box, exports a tracking-box or tracked-dither MP4 with CSV, and plays the result in the desktop window. Both modes passed the synthetic translation test. Real-footage and laptop performance verification remain pending.
- The release order below reflects current project priorities. TASKS.md and HANDOFF.md hold ownership and handoff records. Their initial implementation status predates the CLI and desktop build.

### Live Studio build

Open `.nexus-runtime/release/Project Nexus Live Studio v12.exe` and use **Save preset…** or **Load preset…** below the preview. The preset folder starts with **softdots-bright-halftone**, using all four Soft Dots tabs from the supplied screenshots. Presets store the look, style settings, tracking mode, output size, and preview quality. The source video, timeline position, and per-clip tracking selection are picked for each job. Image overlay presets reference the image file.

**Live controls → Stability → Analyze footage before tracking** checks forward and backward motion across the clip before preview or export. Nexus reuses the local analysis across looks and uses it to guide features, outlines, tracked boxes, and surfaces. The first scan takes time and shows its progress.

**Live controls → Stability** follows targets and contours across frames, smooths tone for full-frame dither, and carries People silhouette masks through brief misses. It starts enabled on Outline detection and Ethereal subject glow. Use Motion response to reduce lag and Hold missing to control how long targets persist. **Dithering** beside **Live controls** opens a separate window and applies a screen over the finished image and retains its settings when you switch looks.

Nexus offers to save changes before replacing an edited style. **Cancel** keeps the current look and settings. Soft Dots and tracking controls refresh the current frame and also work during **Play preview**. **Preview quality** offers Auto, Performance, Balanced, and High. Auto adapts the working resolution during playback. The size under **Advanced → Presets & export** controls the exported video separately.

Live Studio v2 exports 8-bit H.264 MP4 with a bundled offline FFmpeg encoder. It verifies the dimensions, rate, frame count, and first and last frames before publishing. The export summary reports tracking gaps separately from the number of video frames. [DaVinci Resolve 20 codec support](https://documents.blackmagicdesign.com/SupportNotes/DaVinci_Resolve_20_Supported_Codec_List.pdf)

### Live controls

**Live controls** opens a single window for the current look. **Appearance** holds effect opacity, tint, animation speed, and applicable line or pattern settings. Look-specific tabs appear as needed, including Soft Dots, ASCII, Outline, CCTV Studio, and Torus settings. **Advanced** holds tracking and detector setup, layer switches, preset selection, and export size.

### AI person isolation

Open **Live controls → Isolation**. **Apply effects to** limits the selected look and Global dither to the subject or the background. **Matte view** shows the soft mask, while **Subject cutout** and **Background cutout** fill pixels outside the selected part with the chosen color. Refine improves edge detail and Shrink / expand adjusts coverage. Exports are opaque MP4 files with the fill baked in.

The Windows build uses the official [Robust Video Matting](https://github.com/PeterL1n/RobustVideoMatting) MobileNetV3 model locally through ONNX Runtime. Source builds can run `nexus_models/install-matting.ps1` once to fetch the verified model and install `onnxruntime==1.23.2` in the Nexus environment. Run `build-nexus.ps1` to package the model, its license, and ONNX Runtime with the Windows app. The model is designed for people.

### Selective CRT and trail controls

**Live controls → CRT settings → Selection** masks CRT to light ranges, outlines, tracked detail, or an approximate depth band. Under **Trails**, increase **Trail outside selection** to let the selected streaks bleed beyond the mask. **Gradient map** assigns preset or custom colors to phosphor drive or source luminance.

**Live controls → Appearance** has **Trail frequency** and **Trail smoothing** for CRT, Motion vectors, Signal web, outline echoes, and Matrix ASCII. The CRT Trails tab also sets the amount of time retained in the phosphor history.

### Vector design, animated outlines, and glow looks

**Motion vectors → Live controls → Vector design** separates stroke profile from arrowhead placement. Try **Slit**, **Variable width**, **Comet**, **Twin rail**, or **Dotted**. Place arrowheads at either end, at both ends, or repeatedly along the path. Set **None** for pure streaks. **Reverse arrowhead direction** turns the heads independently of tracked motion. **Placement along line %** moves the heads inward.

**Outline detection → Outline settings** has **Stroke finish**, **Path animation**, and **Light animation**. Move or reveal a contour with Ripple, Breath, Drift, Jitter, or Trace on. Use Pulse, Chase, Flicker, Spark, or Color sweep for light along the stroke. The shared **Lighting** tab controls the bloom.

**CRT streaks → CRT settings** groups **Phosphor**, **Trails**, and **Tube**. Persistence uses recent video frames. Streak strength, length, and angle control directional smear. Scanlines, RGB separation, grain, and color specks shape the tube finish.

**Ethereal subject glow → Aura settings** controls the tracked matte, rim, inner glow, halo radius, breathing, and particles. **People** uses an offline pose silhouette where the model finds one. **Faces** uses a feathered aura around the detection. Start with **Ethereal · Face aura** in the preset menu for faces.

### Subject layers and tracked torus

Choose a region look such as **Ordered dither** or **Pixel mosaic**. Draw a box on frame one, then use **+ Add layer** to add up to five subjects. Select a layer to change its look and Live controls. **Select region** brings back the numbered boxes for adjustment. Presets save each layer’s look and tracking settings. Draw new boxes when opening another clip. A multi-layer export includes a layer column in its tracking CSV.

**Detector settings…** on each subject layer has search range, a maximum travel per frame, movement smoothing, match strength for recovery, and how long to hold a box after losing the subject. Lower travel to reject jumps. Increase search range or travel for quick motion. Preview and export share the motion settings.

**Organic torus → Torus settings → Tracking** binds the ring to video points. Adjust the center follow, filament pull, and visible tethers. Choose **Free ring** for procedural motion without a video anchor.

Turn glow on or off in **Live controls → Lighting**. **Shapes & vectors** uses drawn overlays as the source. **Effect only** also includes other pixels changed by the look. **Whole frame** includes the footage.

In **Live controls → Text → Content & order**, choose how pasted text is split and whether snippets read down the frame, up the frame, or stay assigned to track IDs. Reading order updates as points pass each other. **Typography** controls the typeface, weight, spacing, case, alignment, size, opacity, and color.

### Ordered dither and detectors

Choose **Ordered dither → Live controls → Dither** for screen type, cell size, tone levels, contrast, brightness, and palettes. **Pixels**, **Signal**, **Tracking outline**, and **Overlay** offer dedicated controls for region effects. The automatic CCTV, thermal, archive, poetic, and signal looks have **Scene style** controls. Save changes with **Save preset…**.

For a tracked effect, draw a box around the subject on frame one, then play the preview. **Select region** returns to frame one. For a planar surface, select **Surface corners** under **Advanced → Tracking** and click four corners clockwise from top left. The guide below the preview gives the next instruction.

**Live controls → Detector** and **Advanced → Tracking** open the same settings window. Automatic scene looks can follow features, motion or brightness blobs, colored areas, faces, eyes, smiles, cat faces, people, hands, or feet. Hands use palm detection. Feet require visible parts of a full-body pose. **Foliage (color estimate)** follows green and yellow-green areas. Color regions include RGB and CMYK-like hue bands and custom hue tolerance.

The hand and pose detectors use the bundled Apache-2.0 OpenCV Zoo models and run locally. [OpenCV Zoo models](https://github.com/opencv/opencv_zoo)

**Advanced → Preview** has the performance light, optional delivered FPS, preview copies, and a faster region tracking preview. The faster option lowers tracking work while you preview a box or surface. Disable it when checking exact placement before export. Frame catch-up applies to automatic or untracked playback.

### Lines, glow, and Organic torus

Open **Live controls → Appearance** to set line width in pixels and density across the rendered looks. **Auto** keeps each look's original width. **1.00** is one output pixel. Fractional values reduce the stroke coverage. Density removes a subset of rendered paths while tracking continues.

Under **Live controls → Lighting**, set **Luminance** to brighten or darken the result and **Glow** to add a halo around highlights. **Radius** spreads the halo and **Threshold** sets how bright a pixel must be to emit one. **Effect only** follows pixels changed by the look, and **Whole frame** includes the source image.

Select **Organic torus** and open **Live controls → Torus settings** to adjust the ring's shape, seeded filament bundles, scatter, motion, and colors. Set **Backdrop brightness** to zero for black. Save these controls together with the look using **Save preset…**.

### Soft ASCII

Select **Soft ASCII** for source-colored glyphs over the Soft Dots backdrop. To copy an existing look, load any Soft Dots preset and click **Live controls → Soft Dots → Use ASCII glyphs**. **Soft ASCII · Bright halftone** is also available in the preset menu.

**Soft ASCII settings** separates grid spacing from glyph size and stretch. **Tone** controls the adjusted brightness at which glyphs appear and reach full strength. **Tone bands** filters the original shadows, mids, highlights, or a custom band. Use fixed glyphs or a tone ramp with optional dithering, and set the glyph color, blend, backdrop, and finishing grade independently. Saved presets include these controls.

### Preview and diagnostics in Live Studio v4

Nexus prepares and reuses a smaller local playback copy for high-resolution clips. The first preparation shows progress. **Preview quality** controls the effects preview. The export continues to use the original footage and selected export size. For small manually selected targets, Nexus uses the source to preserve detail. **Advanced → Preview → Use preview copies** lets you compare either decoder path.

**Inspector → Performance** shows the current activity, decoder path, stage timings, recent latency, skips, seeks, and buffering totals. GPU polling runs only when requested. **Events** keeps recent warnings and errors, and **Save report…** includes frame and stage timings plus event context. Important events are saved in the project-local logs folder. Use **Restart preview** to restart the decoder at the current position.

### Creative tools in Live Studio v3

- **Loop** sits below **Original** and is on by default. It repeats the source preview and exported-video playback.
- **Live controls → Line motion** adjusts vertices, branches, and animation. Set fractional line widths on **Appearance**. Pulse, Stretch, Sway, Glitch, and Traveling dash are available. **Advanced → Presets & export** includes Pulsing network, Branching vectors, and Signal sweeps.
- **CCTV Studio** is an editable version of CCTV collage. Under Overlay videos, add or duplicate up to eight tiles, set their order and blend, and click **Place on preview** to position one on the preview. Tiles can follow a track, repeat the current source, or use another local video. **Text & HUD** edits four captions and the track text. Tokens `{id}`, `{time}`, `{frame}`, and `{count}` supply live data where relevant.
- **Live controls → ASCII studio** offers ordered screens, error diffusion, image sampling modes, tone masking, glyph sets and sorting, custom gradient stops, and matrix-style motion.
- **Live controls → Outline settings** covers detection, depth selection, and rendering. Depth uses focus, scale, composition, or vertical perspective cues from the image. Narrow **Depth range** to isolate a band. The estimate depends on the shot. Outline detection exports video without a tracking CSV.
- Hover over or focus a control in the look panels for its explanation. **Save preset…** includes the new controls. External tile videos remain linked by path.

### Tracking Lab build

Open `Project Nexus Tracking Lab.exe` for **Clean blobs**, **Line network**, **Motion vectors**, **Word scatter**, and **ASCII texture**. The first four draw graphics over the original footage. Soft Dots and the earlier looks remain in the Look menu. The new build starts with Clean blobs.

**Advanced → Tracking → Detector settings…** groups the detector, threshold, detection interval, target count, and spacing. These settings update while playing or paused. Contour-based detectors offer motion, bright, and dark blobs, with area filtering. Features use a relative corner-strength threshold. Mark and link styling updates without reseeding the active track. Detection changes can re-seed IDs.

Paste any text under **Text** and split it into lines, words, or phrases. Labels are assigned by track ID and skip overlaps. Control format, font, color, density, and whether each mark is a shape, text, both, or neither. **ASCII texture** provides a custom glyph ramp, size, color, backdrop, and optional ordered dithering. ASCII without tracking marks exports just the MP4. Visual controls and pasted text are saved with Nexus presets.

All four detectors and five new looks were tested separately. The 540×960 synthetic demo exported all 72 frames in each mode. Demo exports and an example custom-text preset live in `.nexus-runtime/tracking-lab-demo`. For the detection controls, see [TouchDesigner's Blob Track TOP guide](https://derivative.ca/UserGuide/Blob_Track_TOP).

### Soft Dots build

`Project Nexus Soft Dots.exe` opens with **Soft Dots**, a full-frame halftone based on the supplied clip and screenshot settings. It uses a stable grid of source-colored, brightness-sized circles over a blurred image. At 2560 × 1440 the supplied export measured 13.21 px horizontally and 21.96 px vertically. The Nexus preset measured 13.19 px and 22.02 px on a clean swatch at that size.

The **Soft Dots** tab in **Live controls** groups dot size, blend, opacity, coverage and grid, backdrop mode and softness, tone and final blur, and color and tint. **Reset to reference** restores the visible settings from the screenshots. **Presets & export** can save variations. The demo and reusable preset are in `.nexus-runtime/dots-demo`.

The effect applies directly to any supported clip and produces a silent MP4. **Dots only** composites over black for MP4. The pre-effect version of the supplied video was unavailable, so the measured grid and visible settings were matched independently. The reference is an output from [ASCII Magic’s Dots style](https://www.ascii-magic.com/docs/styles).

### Timeline and Inspector build

- **Advanced → Tracking → Detector settings…** controls automatic tracking response and the box range. The minimum is a search target based on available picture detail. The maximum is a firm cap. Set animation speed to zero in **Live controls → Appearance** to freeze time-driven graphics while tracking continues. **Layers** holds scene switches. **Presets & export** holds saved looks and output sizes.
- The main timeline previews the selected frame before export. **Original** compares it with the source at the same point. **First frame** returns to the start for manual target selection. Automatic seeks initialize tracking near the selected frame for speed, so exact IDs can differ from the sequential export. Manual tracking may need to process intervening frames, and the app shows buffering progress.
- **Inspector** shows video metadata, Windows hardware, and live resource samples. GPU engine load appears when Windows exposes the relevant counters. Render throughput and ETA come from processed frames and appeared in testing. Exports retain the existing silent MP4 and CSV formats.

### Auto Looks build

The Windows executable is `.nexus-runtime/release/Project Nexus Auto Looks.exe`. Drop a clip, choose a look, preview the first four seconds, and export. Advanced opens output size, opacity, detail, tint, presets, and the existing subject and surface tools.

- CCTV collage uses tracking chips, crop insets, and a viewfinder. Signal web adds curved links, trails, and coordinate labels. Amber archive has a warm grade, grain, and dashed connections. Thermal scan uses a blue luminance palette. Poetic traces uses a green grade, linked marks, and original short phrases.
- Automatic looks use persistent IDs on image features and track them with optical flow. Labels and box sizes are part of the design. Thermal labels report image luminance. The automatic CSV stores source-pixel centers and a visual radius, plus the stable ID.
- Tests on a generated 540×960, 72-frame clip held 27–49 IDs from beginning to end. All five modes exported successfully at 44–77 fps on that clip. The planar regression and automatic UI export also passed. Results vary with motion and source resolution.
- Visual references were supplied in chat. Technique references include [Derivative's Blob Track TOP](https://docs.derivative.ca/Blob_Track_TOP) and [Xtal's edge and blob tracking project](https://www.patreon.com/Xtalcalx/posts/project-file-toe-140808783).

### Effect Studio build

- Subject box uses CPU CSRT. Surface corners uses optical flow and a perspective transform. Select four corners clockwise from the top left on a textured flat surface. Right-click to undo the last corner.
- Tracking outline, Ordered dither, Pixel mosaic, Signal grid, and Image overlay can run against either type of track. Set opacity, detail size, and tint, or use a preset. PNG overlays can carry transparency. Image Overlay presets save a reference to the chosen image, so keep it at that location or choose it again after moving the preset. Presets omit the source clip and selection.
- Preview look shows the first-frame styling. Track & export produces a silent MP4 and a CSV in source-frame coordinates. Surface CSVs include four corner positions. Full size, Compact at 75%, and Small at 50% control output dimensions while retaining frame rate. The original stays intact. A lost surface stays lost for the rest of that run. There is no automatic reacquisition yet.
- The release artifact is `.nexus-runtime/release/Project Nexus Studio.exe`. The sample clip, overlay, and exports are in `.nexus-runtime/studio-demo`.

### Synthetic benchmark on the target laptop

| Run | Processing speed | Export size |
| --- | --- | --- |
| 720p planar Signal grid, Full | 44.8 fps | 1,808,182 bytes |
| 720p planar Signal grid, Compact | 55.3 fps | 1,259,492 bytes |
| 720p planar Signal grid, Small | 70.6 fps | 545,570 bytes |
| 1080p subject Ordered dither, Full | 7.4 fps | 8,377,080 bytes |
| 1080p planar Image overlay, Compact | 30.1 fps | 574,241 bytes |

The 720p planar test tracked all 36 frames, with median corner error of 0.29 px and maximum error of 4.62 px. On the 1080p test, CSRT decode and tracking took 2.8 fps at native resolution and 9.6 fps with the Studio's smaller working image. The maximum difference in box centers between those runs was 6.0 px. These are single-run results on synthetic clips. Real footage, long clips, and peak memory still need verification.

## Release 1 — Track a region in the Windows app

1. Make **Track** the primary workflow. Let the user drop or browse for a clip, view the first frame, and draw a box around the target once. Convert preview coordinates to source pixels, including when the preview is scaled or letterboxed.
2. Run the existing CSRT baseline automatically after the user starts tracking. Keep the UI responsive and provide progress and cancellation. Retain the existing CLI as a development and batch entry point.
3. Show a playable review with the tracking box over the original video. Mark lost frames clearly, and make it easy to find and inspect them.
4. Export a tracked preview and a CSV with frame index, status, and box coordinates. Leave the source untouched. Handle invalid inputs and output collisions clearly, and avoid publishing partial exports.
5. Package a Windows executable and verify the complete workflow on the target laptop. Test translation and scaling on synthetic ground truth and exercise representative real clips with camera motion, blur, occlusion, and targets leaving the frame. Record overlap error, loss and drift, processing speed, and peak memory at 720p and 1080p. Use the measurements to set realistic targets.

Release 1 is complete when the user can open the executable, drop in a clip, draw one box, see what the tracker followed and where it lost the target, and export the result without using a terminal.

## Later releases

| Priority | What the user can do | Scope |
| --- | --- | --- |
| 2. Correct and recover tracks | Scrub to a frame, redraw the target, and continue tracking. | Add starting from a later frame and manual re-seeding first. Evaluate reacquisition after occlusion and visibly flag uncertain matches. |
| 3. Track a supplied reference image | Drop in a reference image such as a logo alongside the clip. Nexus locates matching appearances and tracks from a verified match. | Start with conventional OpenCV matching. Evaluate automatic target suggestions separately for clips without a supplied reference. |
| 4. Attach graphics and effects | Pin an image, label, blur, or dither effect to a track. | Store position and scale first. Add rotation and planar corner tracking for signs, screens, and other flat surfaces. Define what happens to overlays when the track is lost. |
| 5. Extend tracking | Follow several targets or use a mask that follows an object's outline. | Add multiple tracks and assess optional AI for detection, re-identification, and segmentation after measuring the baseline and its limitations. |

## Target machine and constraints

Windows laptop with an Intel Core i5-11400H, 24 GB RAM, and NVIDIA RTX 3050 with 4 GB VRAM. Keep the baseline CPU-first and stream frames to control memory use. The packaged tracking workflow should run offline without model downloads or CUDA. Use GPU or AI features only if they materially improve tracking and fit the laptop.
