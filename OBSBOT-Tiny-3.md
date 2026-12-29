# OBSBOT Tiny 3: its manual, and what it does in practice

A USB webcam on a motor: it pans, tilts, zooms and focuses. my-camera films it with `picture = macos`
and turns it with `control = uvc` ([README](README.md), "The config").

## Filming with it

- **How far it turns:** its manual says tilt 32 to -60 and pan -130 to 130. Its motor goes on, down to about
  tilt -143, where it ends by itself. Sent to an angle it stops at tilt -59; my-camera pushes it on by speed,
  so a saved view is found again wherever it was, straight down and beyond too. Past its manual's range is
  its owner's decision: whether that wears it is not known.
- **To stay inside its range and film from straight above,** tip the camera with its base by 30 degrees, or
  place it to one side of what it films, so that it looks there at a slant.
- **Switch *Auto Sleep* off:** OBSBOT Center, tab *More*, *Device Sleep*. It comes switched on, at 2 minutes:
  that long after its picture is closed the camera falls asleep and turns away, and it does not always
  come back. Switched off it stays where it was aimed.
- **With *Auto Sleep* on, name a preset with every still, film and live picture:** it turns the camera back
  before anything is taken.
- **OBSBOT Center steers it past its range, here to tilt -93, and cannot store that as a preset;** my-camera
  can: `my-camera save hopper`, or `s` and a number in `my-camera live`.
- **Its own presets and my-camera's are two lists.** OBSBOT Center sets the camera's; neither the USB video
  class nor OBSBOT Center's OSC has a request that sets one, only its maker's SDK. So my-camera keeps
  its own, which OBSBOT Center does not show.
- **To see where its range ends while placing it,** open `my-camera -V live` with `pan = -80 to 80` and
  `tilt = -60 to 32` in the config and an edge for each: on its side, `rotate = 90`, `right` for pan and `bottom` for
  tilt. An edge that is red is the side it looks too far to. Moving the camera itself towards that side and
  turning it back with the cursor keys makes it green; it films all the same while it is red.
- **Film in 4:3, `size = 1920x1440`:** it shows a third more on the short side than 1920x1080, which cuts that
  off, and the same on the long side.
- **Slow motion, `size = 1920x1080` and `framerate = 120`:** four times the pictures, in 16:9 only, about
  4 MB a second. A second section of the config for the same camera holds it (`[camera desk-slowmo]`),
  with presets of its own.
- **The sound of a machine: not from its own microphone below 120 pictures a second.** There it filters the
  sound down to silence, short knocks included. Name another microphone in `sound`; at 120 its own is fine.
- **On its side it gives a portrait picture**, upright with `rotate = 90`. Software cannot make a landscape
  picture of it: the same picture would only lie on its side. For landscape the camera itself is
  turned a quarter on its mount. Choose by what is filmed: the long side goes along the long side.
- **Its picture is set with the keys of `my-camera live`:** one chooses each setting, `+` and `-` change it. Over USB it lets
  these be changed, its default in brackets: zoom 0 to 100 (0), focus 0 to 100 (automatic), exposure 1 to 2500
  (automatic; by hand 330), gain 1 to 128 (1), white balance 2000 to 10000 K in steps of 100 (automatic; by hand
  5000), backlight 0 to 18 (9), brightness, contrast, saturation, hue and sharpness 0 to 100 (50), flicker off,
  50 Hz, 60 Hz or auto (auto). Read from the camera on 2026-12-26. Tracking, gestures, voice, its sound
  and its sleep are not among them: they are OBSBOT Center's.
- **What is missing at the edge** comes in by 4:3 first, by turning second, by moving the camera away last. A
  step of the pan moves the picture about 1.3 times as far as one of the tilt.
- **Light:** its exposure goes by the whole picture. A white machine before a dark room comes out burnt
  out; filling the picture with the machine cures it.
- **Switch tracking, gesture and voice control off** in OBSBOT Center when it is to stay where it was
  sent: each of them can turn it. What is on is red; a click on a red mode ends it, there is no "off".
  - tab *Console*: nothing red under *Human Tracking* and *AI Mode*, *Zone Tracking* off;
  - tab *More*: every switch of *Gesture Control* (*Locked Target* starts tracking) and *Voice Control*
    (*Track Me*; *Position One/Two/Three* turns it to a preset).
- Take the transport film off the lens. With it nothing is ever sharp.

## The manual, in short

From the "OBSBOT Tiny 3 User Manual EN v1.0" (2026-04-22, 14 pages), read on 2026-12-22, in other words. The
PDF is on <https://www.obsbot.com/download>; a copy on this machine lies in `,manuals/`, which git ignores.

**Hardware**
- 4K lens, a microphone array, an indicator light, USB-C; a 1/4"-20 tripod thread in its base.
- A gimbal with two motors: pan 130 degrees to each side, tilt from 32 up to 60 down.
- Zoom is digital, up to 4 times. Focus is automatic or by hand. HDR is off until switched on.
- macOS 11 or Windows 10 and later, no driver. For 4K, or 1080p at 120 pictures a second: a Mac with an M1 or
  later. 4K also needs a program that supports it.
- Use the cable it came with, on the computer itself or on a hub with its own power. Its bottom getting
  warm is normal.

**Placing it:** on a monitor with its stand, on a desk, on a tripod, or in one of four positions it
recognises by itself:

| position | how | the picture |
|---|---|---|
| landscape | upright, the normal one | as it is |
| portrait | lying on its side, on a mount | turned only by programs that know how, OBS for one |
| downward | hanging above what it films | for drawing, crafts, a piano |
| upside down | hanging by its base | turned by the camera |

**Sleep:** by hand, by pointing the lens straight down until the light goes out; or by itself after a
time set in OBSBOT Center.

**What can turn or zoom it besides a program**
- *Gestures:* one switches the tracking of a person on and off, one zooms to 2x and back, one zooms with the
  distance between both hands.
- *Voice* (English): "Hi, Tiny" wakes it, "Sleep, Tiny" sends it to sleep, "Track Me" and "Unlock Me" switch
  tracking, "Zoom in Closer" and "Zoom out Further" zoom, "Position One" to "Position Three" go to presets
  set in OBSBOT Center.
- *Tracking:* one person, a group, or a hand.
- *Desk mode* tilts it 30 degrees down and straightens the picture; *whiteboard mode* finds a whiteboard
  and enhances it.

**The light**

| light | means |
|---|---|
| blue, flashing | starting |
| green | on, following nobody |
| blue | following a person |
| yellow | losing the one it follows |
| purple | hand tracking, desk or whiteboard mode |
| two flashes | a gesture or a word was understood |
| blue and yellow in turn | firmware update: do not unplug it |
| red, flashing slowly | the update failed |
| red | a fault |
| off | asleep |

**OBSBOT Center** (macOS, Windows) sets all of this: tracking, gestures, voice, sleep time, zoom steps,
presets, HDR, and updates the firmware.

## Learned

What was measured on it or read about it, newest first, each with its source and when.

### 2026-12-23 08:26  #FROM:https://resource-cdn.obsbothk.com/download/obsbot-tail-2/osc/obsbot_center_osc_definition20260508.xlsx

OBSBOT's own list of what OBSBOT Center takes over OSC (as of 2026-05-08, sha256 `a9d6cde69e07`), for
the Tiny 3:

- **Presets: recall one of the first three, and ask which of the three exist and what they are called.** No
  command saves, names or removes one.
- **To an angle** (`SetGimMotorDegree`): pan -129 to 129, tilt -59 to 59, no farther. By speed, 0 to 100, in
  the four directions, with no limit named.
- **Asking where it stands** gives tilt within -90 to 90 and pan within -140 to 140.
- **Tracking: `ToggleAILock` 0 lets go of the target,** `GetAiTrackingInfo` says whether one is held. The Tiny 3's
  list of modes has no "off".
- Zoom, with a speed; focus, exposure, shutter, ISO, white balance; sleep and wake; start and stop of
  OBSBOT Center's own recording, at 120 pictures a second too.
- Its ordinary recording does not work while another program takes the picture.

Not tried: nothing listens on its port here yet.

### 2026-12-23 01:00 to 01:10  #FROM:OBSBOT Center 2.0.18.561, pictures of its tab More, and the camera (firmware 6.6.13.1)

- **Asleep it falls by a setting:** *Auto Sleep*, "when the video stream is not turned on", after 2 minutes.
  Switched off, with every picture closed, it still read pan -1 tilt -93 after 200 seconds.
- *Audio Mode*: Pure Audio ("without any modification"), Spatial (with noise reduction), Smart Omni,
  Directional, Dual-Directional. **"In portrait mode, only Smart Omnidirectional is supported"**, so a
  camera on its side cannot be given the sound that is left alone.
- **Which way its view goes** on its side, `rotate = 90`: a larger pan to the right edge of the picture (-3 to
  6), a smaller tilt to the top edge (-39 to -77). So again on 2026-12-28 (pan 4 to 11, tilt -108 to -90), roll reading 90.
  Put up another way, looking down at tilt 0, a larger pan went to the bottom edge of the same picture and a larger tilt to
  its left edge: a quarter turn further. What its roll reads then is not known; if it is 0, the roll says which way.
- *Not proven:* on its side what it calls tilt is likely done by the wide motor around its base (130 degrees
  to each side), as the view then moves along the long side of its sensor. Against it: sent by angle, its
  tilt still ends at -59.
- Zoom 33 of 100, at 1920x1440, showed the print on a disc about twice as large, with more detail.
- Zoom 100, at 3840x2160, is the middle quarter of the picture's width and height, 4 times as large (measured 2026-12-29).
  It shows hardly more than the same part of the whole picture enlarged; there is no command that moves that part about.
- By hand in OBSBOT Center it went to tilt -93.6, which the program then refused to store.

### 2026-12-23 01:58  #FROM:/Applications/OBSBOT_Center.app 2.0.18 (the texts in its program, its settings files)

- OSC has `/OBSBOT/WebCam/Tiny/TriggerPreset`, `GetPresetPositionInfo` and `PresetPositionInfo`: call a preset and
  list them. No address that sets one.
- Its settings files hold no gimbal presets, and the camera reports their ids and names to the program
  (`onGimbalPresetIdList`, `onGimbalPresetPosName`): they are likely kept in the camera (inferred).
- Setting them takes the SDK, mailed on application, or the camera's undocumented extension unit, to which
  my-camera sends nothing.

### 2026-12-23 00:41 to 00:44  #FROM:OBSBOT Center 2.0.18.561, its message on adding a preset, and its log

- It adds a preset only within pan -80 to 80 and tilt -60 to 60; farther out "the operation will fail".
- Its log writes `cameraEventNotify event_id=16` about 130 seconds after a picture was closed, 23 times:
  likely the camera falling asleep.

### 2026-12-23 00:40  #FROM:OBSBOT Center 2.0.18: pictures of its tab Console and its settings, and its text file `Contents/Resources/locale/en-US.ini`

- **Tracking has no "off":** single, group, hand and whiteboard are buttons that toggle; the active one is
  red. *Auto Zoom* does have one.
- **Gestures and voice are on the tab *More*,** by the names of its texts (the tab itself not seen).
- *Voice Locator* and *Sound Source Assisted Tracking* work in landscape only, and not at 1080P 120.
- The window behind the gear (output, hotkeys, OSC) sets the app, not the camera. OSC there: UDP server,
  port 16284, no host; it was off (`lsof`: nothing on that port).

### 2026-12-22 19:23 to 19:34  #FROM:the same camera, films at 30, 60 and 120 pictures a second, and its USB descriptor

- **120 a second are real pictures.** A film of 32 s held 3863; of 3833 neighbours no two were alike, and
  they stood 8.3 ms apart. It lists 120 for 1920x1080 and 1280x720 only; 3840x2160, 1920x1440 and
  1280x960 end at 30. OBSBOT Center's *slow motion* offers the same: 1080P 120.
- 52 s of it took 210 MB; 54 s at 1920x1440 and 30 took 68 MB.
- **Below 120 the camera filters its sound, at 120 it does not.** Of one quiet scene, 4 s each: at 30 the
  sound lay at -78 dB with stretches of digital silence (-90.3), at 60 at -69, at 120 at -43. All 17 earlier films
  at 30 have such stretches or a floor under -69, 16:9 and 4:3 alike. Whether a setting in OBSBOT Center
  does this was not looked at.
- **A laptop's built-in microphone in the same room heard as much:** a drive tray going out and in stood
  34.5 dB above the quiet with it, 35.2 dB with the camera's own at 120.

### 2026-12-22 18:53 to 18:55  #FROM:the same camera, one view as 1920x1080 and as 1920x1440, and its USB descriptor

- **16:9 is cut out of 4:3.** At 1920x1440 the same disc was as large, the long side ended at the same
  places, and the short side showed a third more: two parts of the machine that no 16:9 picture held
  together.
- Its 4:3 sizes: 640x480, 1280x960, 1920x1440. Its largest, 3840x2160, is 16:9.
- A film of 9 seconds at 1920x1440 had its 30 pictures a second, and sound.

### 2026-12-22 18:13 to 18:30  #FROM:an OBSBOT Tiny 3 lying on its side above a machine, filmed while it turned

- **Pushed by speed it leaves its range.** An angle (UVC pan/tilt absolute) takes it to tilt -59 and no
  further. Turned by speed (UVC pan/tilt relative, selector 0x0E,
  which its descriptor lists) it goes on: -68, -90, -124, and ends by itself at about -143. The pictures
  match the numbers. An angle sent from there brings it back to -59.
- **It stays there, and awake:** at -90 for 4 minutes with its picture open, though the manual has straight
  down as the way to send it to sleep.
- **A speed request is 4 bytes**: which way and how fast, for pan, then for tilt (way 1, 255 for the other,
  0 to stop). The fastest it names is 80 for pan and 120 for tilt. It turns until told to stop.
- **Which way:** tilt 1 raises the number. Pan 1 lowers it, the other way round than one would think.
- **How far:** at tilt speed 20 about 17 degrees a second, after a first 0.1 to 0.2 seconds in which
  nothing moves; up and down alike. Below speed 10 it does not rise at all, though it sinks from speed 3
  on. So: one speed, and the time says how far. A step of pan speed is worth about 1.8 degrees a second.
- **Asked about 500 times a second it answers with old numbers**, and turned on to its end. Push, stop, wait,
  read.
- Its own base stands in the picture, blurred, from pan -80 to -40 at tilt -59.
- At 16:9 the picture covers about 79 by 50 degrees, reckoned from how far 10 degrees of tilt move it.
- **Asleep after looking straight down it read pan -82.** Its picture opened, nothing sent: once it came
  back by itself, once it stayed there, and the still showed its own base.
- It has 19 more controls of the maker's own in an extension unit, 60 bytes each: not described anywhere
  read, not used.

### 2026-12-22 18:00 to 18:03  #FROM:the same camera, turned by angles

- Sent pan 105 and 130 it stopped at 93, sent -105 and -130 at -82, at tilt 0 and at -59, though it
  reports 130 to each side.

### 2026-12-22 16:06 to 16:09  #FROM:the same camera

- It often reads back 1 degree less than a negative number it was sent (tilt -59 reads -58).

### 2026-12-22 15:27 to 15:46  #FROM:an OBSBOT Tiny 3 on macOS, OBSBOT Center running, my-camera's first runs

- **It falls asleep 2 minutes after its picture is closed** (123 s), and only then turns to pan -81.
  Until then it stays where it was sent and can be turned with no picture open.
- **Asleep, it accepts a turn and does not follow it**: it goes on reading pan -81.
- **Its picture wakes it**, in 4 to 9 seconds. Left alone in its sleep it goes back to where it
  looked before (3 times); sent a turn in its sleep it woke at pan 0 (twice) or stayed at -81 (twice).
  So: open the picture, then turn, every time.
- While it wakes it does not answer over USB for 2 to 6 seconds ("Operation timed out"). Once the
  first picture is there, it does.
- **It ignores the value it last followed, axis by axis, even when it has moved since.** Turned to pan
  30, it slept, was sent pan 5 in its sleep and woke at pan 0; then pan 30 was sent 13 times in 19
  seconds and it did not move. Tilt 10 sent with pan 30 moved the tilt alone, pan -20 was followed at
  once. Sent where it is first, then where it is to go, it followed.
- Two programs can film it at once, and it can be turned while it is filmed.
- Its first picture came 1.7 s after its first sound.

### 2026-12-22 13:56 to 14:26  #FROM:an OBSBOT Tiny 3 on macOS, standard UVC requests, the lens film off

- **A transport film on the lens looks like broken focus**: blurred in every direction and the same
  at every focus value. Without it, autofocus is sharp, and so is manual focus: a wall was sharp
  at 50 and blurred at 0 and 100.
- **One SET is not always enough.** Sent pan 20 tilt 30 from pan 0 tilt 30, it stopped at tilt 20;
  sent again, it reached 29. Three of 24 turns ended with the tilt wrong. Read back and send again.
- **It turned to pan -46 when sent pan 0**, where a person sat. Its human tracking is a guess.
- **The picture came lying on its side**, with roll reading 90. SET roll 0 changes neither the reading
  nor the picture: the camera itself says roll can only be read (GET_INFO 1; pan, tilt, zoom and
  focus say 3, read and set). Upright is 90 degrees clockwise, done in software (ffmpeg
  `transpose=1`), which gives a portrait picture.
- Sent pan -100 and 100 it stopped at -82 and 94.
- 50 degrees take 2.5 to 4 seconds. Pan 30 held for half an hour; 25 minutes after a later film,
  with no picture open, it read -81, as it did before its first film: likely where it sleeps.

### 2026-12-22 13:21 to 13:26  #FROM:an OBSBOT Tiny 3 (USB 3564:FF02) on macOS, standard UVC requests

- **It can be read and turned from a plain shell**, with no driver, no OBSBOT software and no
  camera permission: GET and SET go to the default control endpoint, claiming no interface. pyusb's
  `Device.ctrl_transfer` claims the interface first, which macOS holds, and so ends in "Access
  denied"; its backend's `ctrl_transfer` on an opened device does not.
- What it reports: pan -130 to 130 degrees, tilt -90 to 90 (its manual: +32 to -60), in steps of
  1 degree (unit: 1/3600 degree); zoom 0 to 100; focus 0 to 100, autofocus on or off; roll 90.
- A SET returns at once and the camera is still turning: 80 degrees took 2 to 3 seconds. Reading
  the position back says when it has arrived, to within 1 degree.
- **Opening its picture turns it**: pan read -81 before a still and 1 after it, nothing sent. With
  no picture open it turns too when told to.
- **It also turns by itself or by another program**: left at 0, it read 60 about a minute later,
  with OBSBOT Center running. Which of the two it was is not known.

### 2026-12-22 13:14  #FROM:https://raw.githubusercontent.com/lxman/obsbot-mcp/HEAD/README.md

- A community MCP server (Node, v0.4.0) controls an OBSBOT Tiny 2 on macOS with a native helper
  that opens the USB device, not its UVC interfaces, and sends standard UVC and vendor requests
  on the default control endpoint. Hardware-verified on a Tiny 2 only.

### 2026-12-22 13:14  #FROM:https://www.obsbot.com/sdk

- OBSBOT's SDK (Windows, macOS, Linux; the Tiny 3 is listed) is mailed after an application form
  and an account login. It covers gimbal, zoom, focus, tracking, presets and sleep.

### 2026-12-22 13:14  #FROM:https://www.obsbot.com/explore/obsbot-center/osc

- OBSBOT Center takes OSC commands for the Tiny series, Tiny 3 included, only while it runs. The
  command reference is a spreadsheet (its entry: 2026-12-23 08:26).

### 2026-12-22 13:10  #FROM:/Applications/OBSBOT_Center.app 2.0.18 (its files)

- Its binary names about 80 OSC addresses, among them `/OBSBOT/WebCam/General/SetGimMotorDegree`,
  `SetManualFocus`, `SetAutoFocus`, `SetZoom`, `WakeSleep`, `/OBSBOT/WebCam/Tiny/SetAiMode` and
  `/OBSBOT/WebCam/Tiny/TriggerPreset`.

### 2026-12-22 13:03  #FROM:the Tiny 3's USB descriptor and ffmpeg's device list

- UVC 1.10; its camera terminal lists pan/tilt, zoom, focus, roll and exposure; one vendor
  extension unit; and a CDC serial port (undocumented).
- Modes: 640x360 to 3840x2160 at 15 to 30 fps, 1280x720 and 1920x1080 up to 120 fps; no
  1600x1200.
