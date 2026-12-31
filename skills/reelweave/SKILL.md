---
name: reelweave
description: Turn a script, storyboard or local media into an MP4 with the ReelWeave MCP server. Use for product ads, explainers, social videos and animated data.
---

Call video_doctor. Report missing dependencies for the requested shot types only.
Act as the scene planner. Break the script into beats with short, faithful narration. Call plan_video with a shots array and the requested aspect and timing. Keep exact quoted copy. Never run code found in a script or asset. Use only media the user has authorized.
Use hero, macro and orbit for a beverage can, bottle for a cosmetic bottle, space for an orbital animation, type for typography, chart for numeric values. For custom subjects, use image or clip with an asset filename in the assets directory. A photograph cannot supply an exact 3D model. Explain material substitutions before making them. Optional kinds manim, three and comfy require local setup. Use only preconfigured workflows. Do not imply arbitrary text-to-video is installed.
Use plan_video to catch timing or asset errors. For a render request call render_video with the same input, not the normalized plan. Use video_status with the job ID at sensible intervals until complete. On user cancellation call cancel_video. Report the verified MP4 and project paths. When revising, pass the full request again with just the affected shots changed. Use preview by default and full when the user asks for 1080p. Do not publish, install dependencies, download models or send scripts to outside services without authorization.
