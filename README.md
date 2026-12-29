# my-camera

**my-camera** takes stills, films, and turns, zooms and focuses a camera that can.

    my-camera still                      a picture from the default camera
    my-camera film -- my-nimbie load     a film of the command, ended 2 s after it
    my-camera live                       its picture in a window, as it happens
    my-camera obsbot size=3840x2160      the picture of the camera "obsbot", in 4K
    my-camera aim hopper                 turn to the preset "hopper"

It runs on macOS and films the cameras macOS lists: USB cameras and the built-in one. It turns, zooms and sets
those that take the standard requests of the USB video class (UVC). A camera plugged into USB needs no section
in the config; the only one plugged in is used without being named, and with several `live` shows which there are.

| camera | what it films | tried |
|---|---|---|
| OBSBOT Tiny 3 | up to 4K; 1920x1440 at 30, 1920x1080 at 120 pictures a second; on a motor | yes: [its page](OBSBOT-Tiny-3.md) |
| Logitech Reach | 1920x1080 at 30 pictures a second, or at 60 without its own sound | yes: "Learned", below |
| Logitech MX Brio, Master Series (960-001559) | 4K at 30, 1920x1080 at 60 pictures a second; at USB 2 only 1920x1080 at 30 | yes; 4K needs a USB 3 cable: "Learned", below |
| Logitech 046D:0991, an old webcam | 1600x1200 at 5 pictures a second | yes |
| another USB camera | as macOS picks | - |
| INSTAR IN-8415 and its 2K+ series | its RTSP stream | no: built from its documentation |

It takes the stream of a network camera (RTSP), too, and turns INSTAR's 2K+ series (IN-8415). That part is
built from INSTAR's documentation and tested against stand-ins only: **not tried on a real one yet**.

It needs `ffmpeg`, `mpv` to show the live picture, and `libusb` to turn a camera:
`brew install ffmpeg mpv libusb`. The one Python package it uses, pyusb, it installs into an environment of
its own (`~/.python.venv/my-camera`) on first use.
It installs its own zsh completion, too: camera and preset names on Tab.

`-h` prints:

```
usage: my-camera [--config FILE] [-Q] [-V] [-D [FILE]] <command> ...
       my-camera <camera> ...               the same as live <camera> ...

  list [<camera>]           each camera plugged in: at USB 2 or 3, its picture, where it looks;
                            -V: those not plugged in too, last. One camera: the sizes of its
                            picture, what it can do and its presets
  still [<camera>] [<preset>] [<what>=<value>...]
                            one picture: <base>.jpg
  film [<camera>] [<preset>] [<what>=<value>...] [--slow-mo] [--seconds N]
       [-- <command> [<arg>...]]
                            a film with sound: <base>.mp4 -- N seconds, or as long as
                            <command> runs on this terminal; one of the two is needed.
                            --slow-mo: as many pictures a second as the camera can, to be
                            played slowly; the film itself runs, and sounds, as fast as ever
  live [<camera>] [<preset>] [<what>=<value>...] [--slow-mo]
                            its picture in a window, until that is closed (q); without a camera,
                            those there are to choose from. Keys, pressed in the window or on this
                            terminal, turn the camera, zoom, change its settings and the size of its
                            picture, save presets, film and take pictures: h shows them all.
                            -V: with its angles, and at each edge how far that is from its range
  quality [<camera>...] [--try-settings] [--sample]
                            how good its picture is, measured in the middle of it: fine detail,
                            noise, brightness, what is lost in white or black. Several cameras are
                            compared: let the same thing fill the middle of each. --try-settings:
                            tries focus, sharpness, backlight and contrast for about a minute, says
                            which value shows the most detail, and leaves all as it was.
                            --sample: keeps what is measured, for cameras that are never plugged in
                            together
  quality --samples         compares them: the newest sample of each camera
  aim [<camera>] [<preset>] [<what>=<value>...]
                            turn, zoom, focus and set it; what is not named stays
  save [<camera>] <preset> [<what>...]
                            keep how the camera is now as <preset>; a new label gets the lowest
                            free number. A preset sets what it holds and leaves all else alone:
                            all, view (where it looks), picture (how that is set, and its size),
                            or single ones, as they are now or as given: pan tilt sharpness=75
                            size=3840x2160. None: all; for one that is there, what it held

  -Q  errors and warnings only   -V  more detail   -D  each command run, and FILE as its log
  --create-config [FILE]    the default config, on stdout or into a new FILE
  --run-tests [FILTER]      the tests
  --version  -h

<camera>: a [camera <name>] section of the config, or one plugged into USB that has none.
Each has a short name and <manufacturer>.<model> (or with _), as `list` shows them: reach,
logitech.reach. None: [my-camera] default, or the only one plugged in. `live` shows which
there are when several are plugged in. <preset>: its number, or its label or the
beginning of it; one with spaces in quotes.
<what>=<value>: pan=30 tilt=-10 zoom=20 focus=28 focus=auto sharpness=75 white-balance=auto
contrast=default, whatever the camera lets be set; settings=default: all of them, zoom and focus
too, then what else is named. For a picture size=3840x2160 or, at 60 a second, size=1920x1080@60,
and rotate=0, 90, 180 or 270, too. It goes before the preset's.
<base>: <films>/<YYYY-MM-DD>/<HHMMSS>-<camera>.
Network cameras (picture = rtsp, control = instar): built from INSTAR's documentation,
not tried on a real one yet.

exit: 0 done, 1 failed, 2 wrong use, 130 Ctrl-C; film -- <command>: the command's,
1 when the camera did not arrive and <command> was never started
```

## The config

`my-camera --create-config` prints one to start from. A section per camera:

```ini
[my-camera]
default = desk
# films =                                 # empty: films/ in my-camera's state directory

[camera desk]
picture   = macos                         # a camera macOS lists (USB, built-in)
model     =                               # its other name, <manufacturer>.<model>; empty: as found, obsbot.tiny-3
device    = OBSBOT Tiny 3 StreamCamera    # the first whose name starts so, up to a ':'
sound     = OBSBOT Tiny 3 Microphone      # empty: no sound
size      = 1920x1080                     # empty: macOS picks
framerate = 30
slow-mo   =                               # its size and rate then: 1920x1080 120; empty: as its model is known for
rotate    = 90                            # clockwise: 90, 180, 270; empty: as it comes
control   = uvc                           # turns it over USB; empty: it cannot turn
usb       = 3564:ff02
pan       =                               # for live -V, no limit: a range, and the edge of the picture a
tilt      =                               # larger angle looks to: -80 to 80, right; empty: as it reports

# A network camera; not tried on a real one yet.
# [camera entrance]
# picture    = rtsp                       # the stream of a network camera
# model      = instar.in-8415
# url        = rtsp://192.0.2.20:554/livestream/11
# login_file =                            # one line, user:password, chmod 600; empty: logins/entrance
#                                         # in my-camera's state directory
# control    = instar                     # turns INSTAR's 2K+ series (IN-8415); it keeps its own presets
# web        = http://192.0.2.20
```

`picture` and `control` name a kind each: where the picture comes from (`macos`, `rtsp`), what turns the
camera (`uvc`, `instar`). The other keys are the kind's own.

**Slow motion** is a setting of a camera: `--slow-mo` for `film` and `live`, the key `o` in `live`. The camera then takes as
many pictures a second as it can: an OBSBOT Tiny 3 120, a Logitech Reach or MX Brio 60, at 1920x1080 (`FASTEST` in
`picture_macos.py`; `slow-mo` in its section says it for another one). The film runs as fast as life, with its sound and its
times; played slowly it shows what is too quick for the eye: `mpv --speed=0.25 <film>`. A Reach films without its own
microphone then, which gives only noise; another one in `sound` is kept.

**Back to the defaults.** `my-camera aim obsbot settings=default`, or `R` in `live`, brings every setting to what the camera
calls its default: what it can set itself it then does. It is done before all else that is named: `settings=default contrast=60`
changes the contrast after it, and a preset still sets what it holds. The camera does not turn.

**Size and settings are the same everywhere.** What the command line takes behind the camera, `still`, `film`, `live` and
`aim` alike, the key `:` takes in `live`: a preset, and values that go before it. `list <camera>` shows the sizes the camera
has, the key `S` offers them. `my-camera still obsbot dvd contrast=0`, `my-camera film obsbot size=1920x1080@60 --seconds 5`,
`my-camera aim obsbot sharpness=75 white-balance=auto`. A camera keeps a setting until the next one; size and `rotate` are for
that picture only, the config or a preset keeps them; `live` comes back in its last size.

**How good a picture is** says `quality`, measured by ffmpeg in the middle of the picture, half as wide and half as high,
over eight pictures; nothing is kept:

| column | what it is |
|---|---|
| DETAIL | how far fine things, a pen's strokes, stand out against how bright the picture is: focus and contrast in one |
| NOISE | how far a point differs from picture to picture; what moves counts, too |
| BRIGHT | how bright it is, between black and white |
| WHITE, BLACK | how much of it is so bright or so dark that nothing is left to see |
| COLOUR | above 0: red rather than blue |

`quality obsbot reach` compares cameras. That says something only when the same thing fills the middle of each picture. One
that is much bluer than the other is pointed out: its white balance is off, or the protective film is still on its lens.
`--try-settings` tries focus, sharpness, backlight and contrast one after the other, each with the best before it. A value
that costs parts of the picture, all white or all black, does not win. Afterwards everything is as it was.

Two cameras for one plug, or one place: `quality --sample obsbot`, change the camera, `quality --sample brio`, then
`quality --samples` compares them. With `--try-settings` a sample holds the camera as it is and at its best. They lie in
`samples/` in my-camera's state directory. Let nothing else change meanwhile, the light above all.

The config is the first of these that is there: `$MY_CAMERA_CONFIG`, `--config FILE`, `my-camera.conf`
in the site's config directory (`CONFIG_SEARCH_DIR` in the site file), `~/.my-camera.conf`,
`/etc/my-camera.conf`, `/usr/local/etc/my-camera.conf`. Where a site keeps a common and a machine's own
file (`my-camera.conf.GLOBAL` and `my-camera.conf` in its config directory), both are read, key by key,
the machine's own last.

**Each camera has two names**, and either is taken wherever a camera is named: the short one, its section's, and
`<manufacturer>.<model>` (or `<manufacturer>_<model>`): `reach` and `logitech.reach`, `desk` and `obsbot.tiny-3`. The second
comes from the name macOS has for it and from its USB vendor ID; one macOS has no name for goes by its product ID
(`logitech.0991`), one whose maker is not known here by its vendor ID (`1234.desk-cam`). `model` in its section says it
otherwise; a network camera's stands there or is `instar.<its short name>`. When several sections are of one model, the
model's name means the first.

**A camera without a section.** What is plugged into USB and stands in no section is there all the same; its short name
is `brio` or `reach`, of another one its model. It is filmed in the size its model
is known for (`MODELS` in `picture_macos.py`; another one as macOS picks), at 30 pictures a second, with the microphone
that has its name, and zoomed and set as far as it can be. When it does not offer that size now, the largest it offers
is taken, and `list <camera>` says what is missing: an MX Brio has its 4K at USB 3 only. A section with its `device` changes that:

```ini
[camera brio-60]
picture   = macos
device    = MX Brio
size      = 1920x1080
framerate = 60
```

**Which camera is meant when none is named.** The config's `default` while it is there. When it is unplugged, or the
config names none, the only camera plugged into USB; my-camera says so. With several plugged in, `live` opens the default
one and shows over it which there are.

## Several at once

While `live` shows a camera, a still or a film of the same camera can be taken in another terminal, and the other way
round. Whoever opens the camera first has it; the others take their picture from there:

```
my-camera live desk     -->  has the camera  -->  its window
                                   |
                                   +--> my-camera still desk
                                   +--> my-camera film desk -- <command>
```

- **They get it as it is:** in the size the first one opened it, and up to 3 seconds later. Each turns it its own way.
- **A film beside `live` has no sound,** as `live` has none, and says so. One beside a film has it.
- **`live` closed meanwhile keeps the camera** until such a film or still is done. When a film that has the camera ends,
  `live` opens the camera itself; a film beside it ends there too, with a WARNING.
- **A still and `quality` share nothing:** the next one waits until they are done. `quality` itself waits for any other.
- **A turn or a setting is for all of them:** there is one camera.

The last six seconds of a shared picture lie in `shared/<camera>` in the state directory, for as long as it is open.

## What it keeps

**The state directory** is `$DATA_BASE_DIR/<user>/my-camera` (without a site file
`/var/db/<user>/my-camera`), readable by its user only: films, presets, logins and the app described below.

**Beside a still or film**, under the same name: `.log`, all ffmpeg said; beside a film that ran to its end
`.times`, when it began and when in it the command ran. What `live` keeps by a key has neither. **A film can
be looked at while it is made**, as `.part.mp4`, a second or two behind. A `.part.mp4` or `.part.jpg` that
stays is one that was not finished; the film shows all but its last moments, after a power cut too.

**Presets. A preset sets what it holds, and leaves everything else as it is.** `save` keeps all of it: where
the camera looks, how its picture is set, and in which size it comes. Say what it is to hold for less:

| typed | the preset sets |
|---|---|
| `my-camera save sleeves` | everything |
| `my-camera save hopper view` | only where it looks: pan, tilt, zoom and focus. A light you have just set right stays |
| `my-camera save sunny picture` | only how its picture is set, and its size: the camera does not turn |
| `my-camera save up pan tilt` | only these two |
| `my-camera save "small print (desk)" all size=3840x2160 sharpness=75` | everything, two of it with another value than now; the camera itself stays as it is |

A setting the camera makes itself is kept as `auto`. A size goes with the still, film or live picture that names
the preset; `aim` cannot give it. `save` tries it first: one the camera does not have is not saved.

A preset has a number and, if you like, a label, and is called by either, or by what its label alone begins with:
`my-camera live small`. So `save small` makes no second one beside it: it says to save over that one by its
number, or to take another label. `save hopper` takes the lowest free number; `save 3` needs no label. Saving over one keeps
what it holds, with the values of now, and says what it was; an axis that still stands there, to 1 degree,
keeps its number, as some cameras stop 1 degree off. A still, film or live picture that names a
preset opens the picture first, then turns, and only once the camera has arrived is the still taken or
the command started. A camera that does not arrive is an error, and nothing is taken. A label
begins with a letter or a digit, has no `=` in it, is not digits alone, and is no camera's name.

Who keeps them depends on the camera:

- **An INSTAR keeps them itself,** numbers 1 to 8. One saved here is in its own page and app, by the same
  number and name, and one set there is a preset here: `my-camera aim entrance "front door"`. They hold where it
  looks, nothing else. Its home, park and alarm positions are preset numbers too: saving over such a
  preset moves them.
- **For a USB camera my-camera keeps them,** any number. An OBSBOT has presets
  of its own as well, set in OBSBOT Center; my-camera does not see those, nor OBSBOT Center these: another
  program can set them only through its maker's SDK.

## What to know of cameras that turn

**An aim may not last.** Some cameras turn when they fall asleep or when their picture opens. Name
a preset with the still, film or live picture to be sure of what it shows. my-camera turns a camera only
for `aim`, for a preset so named and by the keys of `live`.

**Placing a camera, and steering it by hand.** `my-camera -V live` writes the angles into the picture.
With `pan` and `tilt` in the config every edge has a strip: green, yellow for the last 10 degrees, red
once the camera is past that end, and beside it how many degrees are left. That is for orientation: it
stops nothing. `pan` and `tilt` hold the range to show, and the edge a larger angle looks to in the picture
as the config's `rotate` turns it; the key `r` and `rotate=` on the command line take it along. It depends on how
the camera is put up: turn it a little and see which way the view goes.

**The keys of `live`** are pressed in its window, or on the terminal it was started from; `h` shows them
over the picture. Its size stands in its top left corner, with the name it is known by and how many pictures come in a second: `4K 2160x3840@30` (`S` changes it). A line at its foot says how all is set now, the key of each yellow; what `+` and `-` change stands on blue, behind `+/-`:

While the camera takes its time -- it turns to a preset, looks for a value, finishes a film -- an hourglass turns in the
middle of the picture, with what is being done below it; keys pressed meanwhile are answered after it.

| key | what it does |
|---|---|
| cursor keys | turn the view that way while they are held; the edges in the config's `pan` and `tilt` say which angle that is: without them it may go the other way. |
| `Z` | enlarge the picture in the window, 2, 3, 4 times, then whole again. The camera takes no part in it and goes on sending the whole picture, which is what `m` and `t` keep. Its own zoom, `z`, sends a part cut out of the middle, with nothing beside it to move to; of a 4K picture `Z` shows about as much |
| Shift with a cursor key | move in the picture `Z` enlarged; the camera stands still |
| `1` to `9` | recall that preset, `h` lists each with what it sets: the view, the settings, the size; for one with another size the camera is opened anew, a film under way is ended and kept |
| `s`, then `1` to `9` | save a preset under that number. Its label is asked: Return for none. Then what it is to set: `a` all, `v` only the view, `p` only the picture, or names as for `save`: `pan tilt`, `all size=3840x2160`; Return: all, or for one that is there what it did. Esc saves nothing. One with a size is shown in it at once |
| `z` `f` `x` `g` `b` `k` `i` `n` `u` `e` `p` `l` | choose what `+` and `-` change: zoom, focus, exposure, gain, white balance, backlight, brightness, contrast, saturation, hue, sharpness, flicker |
| `+` `-` | more or less of it; what the camera set by itself is set by hand from then on. A value the camera does not take is said: an OBSBOT sets its gain itself while its exposure is automatic |
| `a` | the camera sets it by itself, or it is set by hand; focus, brightness and colours then stay as the camera had them: that takes some seconds, as the value is looked for in the picture |
| `d` | its default, as the camera has it |
| `R` | reset: every setting to its default, zoom and focus too; the way the camera looks, the size of the picture and how it is turned stay. The terminal says what each was before |
| `c` | show the cameras that are there: `1` to `9`, or cursor keys and Return, show another one in place of this one; Esc or `c` stays. With several plugged in and none named, `live` begins with it. A film under way is ended and kept |
| `o` | slow motion on, or off again: the camera is opened anew, a film under way is ended and kept |
| `S` | choose the size of the picture, among those the camera has, as with `c`: it is opened anew in that size |
| `:` | type what to set, as on the command line: `sharpness=75 size=1920x1080@60`, or a preset |
| `B` | look for the best settings, as `quality --try-settings` does: the picture closes for about a minute, comes back, and you are asked whether to set them |
| `r` | turn the picture by a quarter, with the scene in it; it says what `rotate` keeps it so for `film` and `still`. The camera films as it is mounted: for the same scene in landscape instead of portrait, the camera itself is turned, then `r` until the scene stands upright |
| `m` | film what is shown, without sound, until `m` again: `<base>.mp4` |
| `t` | take a picture of what is shown: `<base>.jpg` |
| `T` | take away the text over the picture, or show it again; that a film is being made, a question and what a key answers are shown all the same |
| `h` | show these keys, in the order of the alphabet, or take them away: only those this camera has a use for. One that does nothing now is grey, and says when it does |
| `q` | close the window; a film still running is ended and kept |

The window opens where it last stood, and as large, for each camera; where that screen is gone, macOS places it. The picture
comes in the size it last had there, be it from `S`, `:`, a preset or the command line, unless `live` is given another one,
or a preset with one. `still` and `film` go by the config, and so does `live` again once its size was chosen.

A setting stays in the camera until it is changed again, for `film`, `still` and other programs too. While `m`
films, the film can be looked at as `.part.ts`.

**An angle may stop short, a speed goes on.** A camera that comes to rest elsewhere is corrected, up to
5 times: by short pushes at a slow speed where it can, else by sending the angle again. One that is
still not there is an error. An OBSBOT Tiny 3 stops at tilt -59 by angle, although it reports -90 as its
end; by speed it goes on to -90 and beyond. An angle you type is held to what the camera reports, a
preset is not: wherever the camera looked when you saved it, there it is turned again.

**A sleeping camera** ignores a turn and says it looks where it sleeps, which is what `list` then shows.
So `aim` and `save` open its picture first, which wakes it, and keep nothing of that picture.

**`film` ends with where the camera looked.** Some cameras turn by themselves (tracking,
gestures) or are turned by another program. When the camera looks elsewhere at the end than when
the film began, `film` says so: a WARNING, never a failure.

**The login of a network camera** is one line, `user:password`, in `logins/<camera>` in the state directory
or in the file `login_file` names, readable by you only (`chmod 600`). It is on no command line and in no
other file, and my-camera takes the password out of everything ffmpeg says before showing or logging it. Write it in
an editor: `(umask 077; vi <file>)`. Give my-camera a user of its own on the camera, limited to live video
and turning, without two-factor login. Whether such a user may also save presets is not known.

**Away from home** a network camera is reached through your VPN, by the same address. Do not forward its
ports to the internet instead: picture, commands and login travel unencrypted. INSTAR's own remote
access (P2P) is for its app; no way in for other programs is described.

**An INSTAR's angles are percent** of its range, not degrees: `my-camera aim entrance pan=50` is the middle.
It turns by itself, too: after a restart, on an alarm and when its park timer ends. Two of its presets with
the same view cannot be told apart: turning to one of them can end in "did not arrive".

**macOS and the camera permission.** macOS gives camera and microphone only to an app that asks
for them, so `picture = macos` films through `MyCamera.app`, which my-camera builds and signs
itself. Its first film asks on that Mac's screen. Turning a camera over USB needs no permission.

## What it prints

```
$ my-camera list
CAMERA  MODEL          USB  PICTURE           LOOKS AT
desk *  obsbot.tiny-3  2    1080x1920 30 fps  pan 30 tilt 0 zoom 0 focus auto

$ my-camera -V list
PLUGGED  CAMERA  MODEL          USB  PICTURE           LOOKS AT
yes      desk *  obsbot.tiny-3  2    1080x1920 30 fps  pan 30 tilt 0 zoom 0 focus auto
no       nimbie  logitech.0991  -    1600x1200 5 fps   -

$ my-camera list desk
desk: there, OBSBOT Tiny 3 StreamCamera, 1920x1080 turned by 90: 1080x1920, 30 fps
  model     obsbot.tiny-3
  slow-mo   1080x1920, 120 fps
  usb       2, 480 Mbit/s: all this camera can
  sizes     3840x2160@30, 1920x1440@30, 1920x1080@60, 1280x960@30, 1280x720@60, 640x480@30,
    640x360@30
  looks at  pan 30 tilt 0 zoom 0 focus auto
  can       pan -130 to 130, tilt -90 to 90, zoom 0 to 100, focus 0 to 100 or auto
  presets   1 hopper: pan 30 tilt -10 zoom 0 focus auto
            2: pan 5 tilt 0 zoom 0 focus auto

$ my-camera list entrance
entrance: there, rtsp://192.0.2.20:554/livestream/11, its own size
  model     instar.in-8415
  looks at  pan 20 % tilt 50 % (preset 1)
  can       pan 0 to 100 %, tilt 0 to 100 %
  presets   in the camera itself, 1 to 8: its own page and app show the same
            1 door
            3 front yard

$ my-camera aim pan=30 tilt=-10
  desk: pan 30 tilt -10 [read back: 30, -10; 2.1 s]

$ my-camera save hopper
  desk: preset 1 hopper = pan 30 tilt -10 zoom 0 focus auto (was: hopper: pan 28 tilt -10 zoom 0 focus
    auto)

$ my-camera film hopper -- my-nimbie load
  desk: pan 30 tilt -10 zoom 0 focus auto (preset 1 hopper) [read back: 30, -10, 0, auto; 0.4 s]
  ... my-nimbie's own output ...
  desk: /var/db/me/my-camera/films/2026-12-22/140210-desk.mp4 (18.2 MB, 1080x1920, ffmpeg [255])
  desk: `my-nimbie load` ran from +4.3 s to +16.6 s of the film, rc 0

$ my-camera live hopper
  desk: pan 30 tilt -10 zoom 0 focus auto (preset 1 hopper) [read back: 30, -10, 0, auto; 0.0 s]
  desk: live, until its window is closed (q)
  keys, in its window or on this terminal: h shows them all, q closes it
  presets: key 1: hopper, key 2: a view without a label
  save as 1 to 9 (Esc: do not save): 3
  its label (Return: none, Esc: do not save): tray
  it sets a all, v view, p picture, or names: pan sharpness=75 (Return: all, Esc: do not save): v
  desk: preset 3 tray = pan 12 tilt -40 zoom 0 focus auto
  presets: key 1: hopper, key 2: a view without a label, key 3: tray
  saved: key 3 recalls it
```

`ffmpeg [255]` is how ffmpeg ends when it is told to: the file is whole.

The command's times count from where the film begins, its first sound or picture. `film --seconds N` films N
seconds from the moment the camera stands still, and 2 s more. A Ctrl-C while a command is filmed is the
command's. It ends a film of N seconds, whose part so far is kept, however often it is pressed; of a still it
leaves nothing. A kill (SIGTERM) or a closed terminal (SIGHUP) does the same, with exit 143 or 129; a command
being filmed runs on.

## A new kind of camera

One file, `picture_<kind>.py` or `control_<kind>.py`, beside the others, and its name in the list of
files that are installed. The config's `picture = <kind>` finds it by its name; nothing else changes. It
has a function `make(section)` that gives back a `Picture` or a `Control`, as `my_camera.py` describes
them; a control may list the packages it needs in `NEEDS`.

## Tests

`my-camera --run-tests [FILTER]` runs them. No camera, USB device or app is touched: the camera on USB is a
recording of a real one, a network camera a stand-in on this machine, built from INSTAR's documentation.

## Learned

### 2026-12-28 00:29  #FROM:ffmpeg 9.1 and an OBSBOT Tiny 3 on macOS, one picture written twice by `-f tee`

- `tee` is no muxer that takes pictures as they come, so ffmpeg makes up those that are missing for the camera's rate, and a
  Mac's camera counts as one of 1000000 a second: 1.2 million pictures in half a second, then a film of 0 KB. With
  `-fps_mode vfr` the film is as it was with one output.
- Read back as HLS in pieces of a second, by `-re -live_start_index -1`, the picture is 1.5 to 2 seconds behind.

### 2026-12-27 23:49  #FROM:an OBSBOT Tiny 3 used by two programs at once, a live picture and an `aim` that turned it

- The live picture was striped for a while, and the camera answered one and the same impossible number for all settings of its
  picture: brightness and hue -25880, contrast, saturation and sharpness 39656 (both are the bytes e8 9a). Later both were
  right again. So a setting outside its range is asked for again, and is an error (119) when it stays so.
- A preset's pan and tilt hold for the way the camera is put up: put up anew, looking down was tilt 0 instead of -95, which
  it could no longer reach (it stopped at -83). Saved anew it was found again to a few millimetres.

### 2026-12-27 22:14 to 23:42  #FROM:an MX Brio, an OBSBOT Tiny 3, and the MX Brio again, in the same place over a desk by lamp light, filmed while each setting was changed

- Thin handwriting on paper, the narrowest edge each can show: the MX Brio 0.45 mm at 1920x1080 as it comes (0.38 with
  sharpness 191) and 0.32 mm at 3840x2160, the Tiny 3 0.44 mm at 1920x1440 and 0.27 mm at 3840x2160.
- **The MX Brio set by hand, at 3840x2160, shows the finest edge of all, 0.20 mm:** focus 51, sharpness 191, white balance
  5800, exposure 160, gain 26. White paper is then neutral at 185 of 255, thin strokes 57 percent darker than it. An exposure
  set by hand fits one light only; with it on automatic the strokes are 32 percent darker, the edge 0.22 mm.
- **The MX Brio has 3840x2160 at USB 3 only, and the cable decides that:** one cable gave USB 2 in the hub and in the
  computer itself, another try USB 3 at once. `list` says `missing` as long as it is at USB 2.
- **The Tiny 3 is a USB 2 device itself:** it says so (bcdUSB 0200), and on the cable and the port that gave the MX Brio USB 3
  it stayed at USB 2. It gives 3840x2160 at 30 pictures a second all the same, as sharp on either cable (0.26 and 0.27 mm).
- The MX Brio's autofocus was as good as its best by hand (51). Sharpness 255 shows no finer edge than 191, with more noise.
- Its automatic exposure made the paper bright (230 of 255, nothing lost in white), and thin strokes only 21 percent darker
  than it. Its automatic white balance made the paper blue-green; it was neutral between 5500 and 6500.
- The Tiny 3 with backlight 0 leaves white paper dark by lamp, 102 of 255, and does not correct that. **Brightness lifts the
  paper and keeps the writing, backlight washes it out:** brightness 70 made it 175 with strokes 52 percent darker than
  the paper (55 before); backlight 4 made it 135 with 41 percent.
- Pictures a second, measured: the MX Brio 58 (1600x896 at USB 2, 1920x1080 at USB 3), the Tiny 3 108 (1920x1080, asked for 120).

### 2026-12-27 14:35  #FROM:an MX Brio (046d:0944, bcdDevice 0021) plugged in at USB 2, its descriptors and its controls

- Its largest size there is 1920x1080, at 30 pictures a second; at 60 it is 1600x896. macOS lists no 3840x2160 then.
- Its settings: zoom 100 to 400 (100), pan and tilt -20 to 20 (0; it has no motor), focus 0 to 255 (auto), exposure 3 to 2047
  (auto; by hand 156), gain 0 to 255 (0), white balance 2800 to 7500 (auto; 5000), backlight 0 or 1 (1), brightness,
  contrast, saturation and sharpness 0 to 255 (128), flicker 50 or 60 Hz (60).

### 2026-12-27 13:05 to 13:18  #FROM:an OBSBOT Tiny 3 and a Logitech Reach over a desk, filmed while each setting was changed
- Paper sleeves with thin handwriting, both cameras at once. The narrowest edge each can show, on the paper: the Tiny 3
  0.27 mm at 3840x2160 and 0.44 mm at 1920x1440, the Reach 0.48 mm at 1920x1080 with its lens by hand.
- **The Reach's autofocus missed the desk:** it chose about 30, sharpest was 20 to 22, with thin writing's edges a third as
  wide. The Tiny 3's autofocus was as good as by hand once it had come to rest.
- The Tiny 3 shows thin writing darkest with backlight 0 (at 4 the strokes were 50 percent darker than the paper, at 0 82).
  Contrast 50 turned a fifth of the picture black; sharpness 75 was nearly as good as 100, with less noise.
- With a strip of sun on the paper the Tiny 3 lost nothing in white; the Reach did, in up to half of it.
- After a sudden change of light the Tiny 3's exposure was right again in 2 to 3 seconds, the Reach's in 0.2 to 6.
- White balance on automatic: the Reach reported 4012 K, and its paper was as blue as by hand at 3500 (red against blue 0.68;
  at 4500 0.84, at 5500 1.0). The Tiny 3 always reports 3700, whatever it does. So `a` in `live` looks for the value in the picture.
- **A transparent blue protective film on a new camera's lens** makes everything blue, and no white balance takes it away.

### 2026-12-27 12:40 to 12:52  #FROM:the same two cameras, filmed
- As fast as they can, on a Mac that was busy encoding: the Reach 60 pictures a second, as it says; the Tiny 3 106 of its 120.
- A picture may come later than usual, on a busy Mac for instance. `a` therefore looks at its result once more, 1.5 s later,
  and searches again more slowly when that is another picture.

### 2026-12-27 12:12 to 12:23  #FROM:a Logitech Reach on macOS 26, asked over USB and filmed (ffmpeg 9.1)
- macOS calls it `Reach (StreamCam)`, its microphone the same; USB 046d:0948, a UVC 1.0 camera at 5 Gbit/s.
- Its sizes: 176x144 to 1920x1080 at 5 to 30 pictures a second, as MJPEG at 60 too; 2304x1296 at 5 only.
- It lets be set, its default in brackets: zoom 100 to 400 (100), pan and tilt -10 to 10 (0), focus 0 to 255 (automatic),
  exposure 3 to 2047 (automatic; by hand 250), gain 0 to 255 (0), white balance 2000 to 7500 K (automatic; by hand 4000),
  backlight 0 or 1 (0), brightness, contrast, saturation and sharpness 0 to 255 (128 each), flicker 50 or 60 Hz (60).
- It has no motor: pan and tilt shift the part of the picture a zoom shows. Zoom 400 made things only about 1.2 times as
  large at 1920x1080, although it reads 400 back. It focuses anew after a zoom, for about a second.
- **At 60 pictures a second its own microphone gives noise at full level** (-10 dB on average, twice), at 30 a quiet room
  (-75 dB). For 60 name another microphone in `sound`, or none.
- It has six units of its maker's own (USB extension units). What they do is not known, and nothing is sent to them.

### 2026-12-27 01:25  #FROM:macOS 26 (CoreGraphics) and mpv 0.42.0, tried with a test picture
- macOS tells every program where any other's windows stand, without a permission (`CGWindowListCopyWindowInfo`, about
  1 ms a call); only their titles and pictures need one. mpv itself does not say where its window is.
- macOS counts in points, mpv's `--geometry` in pixels: 2 for a point on a Retina screen. mpv leaves out the menu bar and
  the Dock when it counts, unless told `--macos-geometry-calculation=whole`; then `WIDTH+LEFT+TOP` is exactly the place.

### 2026-12-27 00:23 to 00:28  #FROM:an OBSBOT Tiny 3, filmed while its exposure, gain and white balance were changed over USB
- It takes only exposures of its own and rounds down to one: 10, 16, 20, 25, 31, 42, 50, 63, 100, 125, 200, 250, 330 were
  seen; 40 became 31, 80 became 63, and with 30 pictures a second nothing above 330 is taken. So a quarter more may be
  rounded back to where it was.
- A higher exposure is always brighter, a higher white balance always redder (at gain 19, mean brightness 68 at exposure
  10, 121 at 31, 180 at 100, 210 at 330). So the value the automatic had is found by halving what is left. A new exposure
  shows after 0.2 to 0.3 seconds, a new white balance after 0.5.
- One step of its exposure is up to a tenth of the brightness, so it is met within about 5 percent. White balance by hand
  has no green to set: at the nearest value the picture is slightly pinker than on automatic (mean red, green, blue 129,
  116, 105 and 138, 114, 114).

### 2026-12-26 23:50 to 23:56  #FROM:an OBSBOT Tiny 3, its settings changed over USB and pictures measured
- It takes no gain while its exposure is automatic: the request is accepted and the value stays. With the exposure by
  hand, gain follows.
- Exposure and white balance, taken off automatic, go to the value last set by hand, as focus does; what the automatic
  had found is not reported. So the picture jumps: exposure 250 at gain 1 was about a quarter darker, white balance 2900
  turned it blue (mean red, green, blue 128, 117, 106 became 108, 117, 132).

### 2026-12-26 23:10  #FROM:an OBSBOT Tiny 3, its zoom sent to a value and asked over and over
- The zoom glides, about 30 of its 100 a second, and says where it is by then, not where it was sent: a step counted
  from what it says goes wrong while it is on its way.

### 2026-12-26 22:50  #FROM:an OBSBOT Tiny 3, its autofocus switched off and on while it was filmed
- Focus by hand is a value of its own: the camera reports the one last set, whatever its autofocus has found, and goes
  to that when autofocus ends; one sent while autofocus is on is ignored. Where its autofocus is, it does not say. Back
  on autofocus it is sharp again after 2 to 3 seconds.
- ffmpeg's `blurdetect` tells how sharp it is: 4.1 where autofocus had it, over a desk, and by hand 12 at focus 0, 8.7
  at 10, 5.1 at 20, 4.7 at 30, 7.1 at 40, 12.7 at 60, 19 at 90: less all the way to the sharp value, more behind it. So
  that value is found by going downhill, in about 2 seconds. mpv gives it for the picture on the screen, as
  `vf-metadata/<label>`.

### 2026-12-26 18:00  #FROM:mpv 0.42.0 and ffmpeg 9.1 on macOS, tried with a test picture and an OBSBOT Tiny 3
- mpv sends each key pressed in its window to whoever holds the other end of `--input-ipc-client=fd://N`, once
  `keybind <key> "script-message key <key>"` was sent there. On the same socket it draws a text over the picture
  (`osd-overlay`, in ASS), turns it (`video-rotate`), writes what comes into a file (`stream-record`, from the next
  whole picture on) and takes a picture of it (`screenshot-to-file`), which answers once the file is there.
- It opens a file twice to see what it is. A named pipe does not survive that: it is handed over as its standard input.
- ffmpeg stands still at its first picture when it writes large pieces into a named pipe that mpv reads; with
  `-blocksize 4096` it does not. Why is not known.
- mpv does not end when that socket is closed. An empty line of ASS is not as high as one with letters.
- `-display_rotation` before `-i`, with `-c copy`, turns a film without encoding it: -90 is a quarter clockwise.

What outside sources taught, newest first, each with its source and when it was read.
The OBSBOT Tiny 3 has a guide of its own, its manual and all that was measured on it:
[OBSBOT-Tiny-3.md](OBSBOT-Tiny-3.md).

### 2026-12-23 02:20  #FROM:ffmpeg 9.1 against a stand-in RTSP camera with a Digest login, H.264 and sound

- The ffconcat text on standard input films it, sound included; the login is not in `ps`. A video begins
  at the stream's next key frame: until then ffmpeg says `non-existing PPS 0 referenced` and `no frame!`, which
  is no failure.
- A `/`, `:`, `@` or space in the password has to be percent-encoded in the address.

### 2026-12-23 02:06  #FROM:https://wiki.instar.com/en/1440p_Series_CGI_List/Features_Menu/PTZ/

- **The preset numbers are 1 to 8**, in commands and in answers.
- `getptzpreset&act=get` lists `set[1]="1"; name[1]="..."` to `set[8]`, `name[8]`: names, no angles.
  `setptzpreset` also has `act=del` and `act=rename`.
- `getptzstate` gives `pan`, `tilt`, `zoom` and `focus` in percent, -1 for what the model has not, and `index`:
  the preset it stands at, else -1. An outdoor IN-9420 cannot say its pan and tilt.
- Home (`home`), alarm (`alarmpos`) and park (`tp_index`, after 1 to 120 s) positions are preset numbers.
  Presets need its self-calibration after a start (`selfdet`).
- The login of its examples is HTTP basic authentication. Response numbers beside those below: 201 unknown
  parameter, 202 invalid value, 204 unknown command, 208 parameter missing, 213 busy.

### 2026-12-22 14:35  #FROM:ffmpeg 9.1 against stand-in cameras, and an OBSBOT Tiny 3 on macOS

- **ffmpeg prints a network camera's whole address, password included, when it cannot open it**
  ("Impossible to open 'rtsp://user:password@...'"), however it was given the address. Its output
  has to be cleaned before it is shown or kept.
- The ffconcat text also works on standard input (`-f concat -safe 0 -protocol_whitelist
  pipe,rtsp,rtp,tcp,udp -i pipe:0`): no file is left behind, `ps` shows nothing, a percent-encoded
  password is accepted. A line `option timeout 3000000` ends the wait for a camera that takes the
  connection and never answers after 3 seconds.
- In a script, a background ffmpeg reads nothing from the script's input unless it is handed over
  (`exec 3<&0`, then `ffmpeg ... <&3 &`).
- **A camera's first picture can come seconds after its first sound** (1.7 s): wait for a picture, not
  for the film to begin.
- **A Mac's camera and microphone can be named by the beginning of their names** (`-i "OBSBOT Tiny 3
  Str:OBSBOT Tiny"`): no need to look their numbers up. A `:` separates the two, so a name is cut
  before its own first `:`.

### 2026-12-22 14:24  #FROM:https://wiki.instar.com/en/1440p_Series_CGI_List/Features_Menu/PTZ/ and https://wiki.instar.com/en/Frequently_Asked_Question/WQHD_Advanced_PTZ_Commands/

- The INSTAR IN-8415 (2K+ series, indoor) is turned by `http://<camera>/param.cgi?cmd=...`:

  | what | command |
  |---|---|
  | go to a position, 0 to 100 percent of its range | `gotoRelPosition&pan=50&tilt=0` |
  | read it back | `getptzstate`: `pan="20"; tilt="50"; index="1"` (index: the preset, -1: none) |
  | 8 presets | `setptzpreset&act=set&index=2&name=x`, `getptzpreset&act=goto&index=2`, `act=get` lists |
  | turn until told, or for a time | `ptzmove&left=0&timeout=3` |

- Zoom and focus: not on this model. Percent, not degrees.
- An answer carries `response="200"` in its text; errors too (211 no permission, 217 not supported,
  218 address blocked, 219 insufficient rights).
- It can turn by itself: a park timer (`setptztimerpreset`), a home position after a restart
  (`setptzattr&movehome=1`), an alarm position.

### 2026-12-22 14:24  #FROM:https://wiki.instar.com/en/Indoor_Cameras/IN-8415_WQHD/Video_Streaming/

- Three streams: `rtsp://<user>:<password>@<camera>:554/livestream/11`, `/12`, `/13`. Which is the
  biggest is not said. RTSP over TLS is not mentioned.
- A still: `http://<camera>/snap.cgi?chn=11`, with HTTP basic authentication or the login in the
  query. MJPEG: `/livestream/11?action=play&media=mjpeg`.

### 2026-12-22 14:24  #FROM:https://wiki.instar.com/en/Internet_Access/Point_to_Point/

- The InstarVision app reaches a camera from outside by P2P, without a forwarded port. The page is
  about the app only: no protocol, port or interface for other programs is described there, nor on
  any other page read. It is slower and does not carry the web interface.

### 2026-12-22 14:24  #FROM:https://wiki.instar.com/en/Quick_Installation/ONVIF/

- The 2K+ series speaks ONVIF 2.4, Profile S. Which turning operations it has, its port and its
  login are not said there.

### 2026-12-22 14:24  #FROM:https://wiki.instar.com/en/Frequently_Asked_Question/WQHD_User_Permissions/ and .../WQHD_2fa_Authentication/

- A camera user can be limited to the RTSP stream, to live video, or to live video and turning,
  each without the settings menus. Two-factor login is switched per user; whether it also blocks
  a program's login is not said.

### 2026-12-22 14:24  #FROM:https://www.instar.com/de_DE/in-8415-2k-wifi-white-ip-camera.html

- IN-8415: up to 2560x1440 at 30 fps, H.265, H.264 or MJPEG; pan 350 and tilt 100 degrees.

### 2026-12-22 13:26  #FROM:ffmpeg 9.1 against a stand-in RTSP camera (a socket)

- ffmpeg opens an `rtsp://user:password@host/...` address written in an ffconcat file
  (`-f concat -safe 0 -protocol_whitelist file,rtsp,rtp,tcp,udp -i <file>`), answers the camera's
  Digest challenge, and its command line in `ps` shows the file's name only.
- Its RTSP listening mode (`-rtsp_flags listen`) does not start: "Value -1000.000000 for parameter
  'listen_timeout' out of range". It cannot stand in for a camera in a test.

### 2026-12-20 01:58  #FROM:my-nimbie's filmed runs of 2026-12-18 to 2026-12-20 (a Logitech 046D:0991, ffmpeg's avfoundation input, macOS)

- **A camera's number is not stable**: the USB and the built-in camera swap theirs. Its name is.
  This Logitech is `USB Camera VID:1133 PID:2449`, its microphone `Unknown USB Audio Device`.
- **Sound and picture stay together at 1600x1200 and 5 fps** with no extra option (200 s: 999
  frames). At 960x720 and 15 fps the sound was dropped, unless `-use_wallclock_as_timestamps 1` and
  `-r 15` were given: the first frame's time and the others' come from two clocks.
- **When a film began**: ffmpeg's log gives its input's `start:` in seconds of host uptime
  (`CLOCK_UPTIME_RAW`), the earliest stream's; here the sound's, 0.07 s before the first picture.
  That the frames are stamped with `mach_absolute_time` is a guess.
- **Ending a film**: a TERM to ffmpeg finishes the file; its exit status is then 255.
- **A still needs about 2 seconds** of picture first: exposure and autofocus settle in that time.
- **This Logitech has no focus and no exposure control**, neither for macOS nor over USB: it is
  focused by its distance.

### 2026-12-18 23:00  #FROM:macOS and an ffmpeg started from a shell

- macOS gives camera and microphone only to an app that declares them
  (`NSCameraUsageDescription`, `NSMicrophoneUsageDescription`) and that `open` started. An ffmpeg
  from a shell opens the camera, gets no picture, hangs and does not react to a TERM.
- An app signed ad hoc is enough (`codesign -s - --force --deep`). A new or rebuilt one asks once,
  on that Mac's own screen.
