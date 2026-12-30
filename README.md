# LineageOS 23.2 for Nothing Phone (4a) "frogger"

An unofficial LineageOS 23.2 (Android 16) build for the Nothing Phone (4a), SM7635.
It's based on the [FroggerSpace](https://github.com/FroggerSpace) lineage-24.0 trees,
backported to 23.2.

Prebuilt zips and the matching `recovery.img` are on the [Releases](../../releases) page.

## Status

Daily-usable. SELinux is enforcing, and builds are signed with private release keys.

The kernel source is at Linux 6.1.195, with Google's December 2026 Android security tag merged. Zips dated before
20261227 still have 6.1.177.

The Android security patch level is 2026-12-01, from LineageOS's December updates. Zips dated before 20261228 have
2026-10-01. The vendor patch level stays at 2026-04-05, because it covers the stock Nothing and Qualcomm blobs.
Android ties its encryption keys to the patch level, so going back to a build with an older one may need a data wipe.

Working:
- Calls, including VoLTE call audio on the earpiece, mic and Bluetooth
- Speaker, earpiece and headphone audio on Nothing's stock C5.0 audio stack, with speaker protection
- Mobile data, Wi-Fi, Bluetooth and NFC
- All cameras, audio, sensors and display
- Fingerprint and face unlock
- Haptics and charging
- Glyph lights, through the bundled Glyph app
- Nothing Camera (stock), including night mode, video and full-quality background processing

Known gaps:
- Miracast is built from stock B4.1 blobs, but it hasn't been tested on a device.

## What's changed from upstream

Each changed project has a `frogger-23.2` branch in a fork. [`local_manifests/frogger.xml`](local_manifests/frogger.xml)
points to those forks.

| Project | Main changes |
|---|---|
| device/nothing/frogger | Backport to 23.2, NFC detection fix, enforcing SELinux policy, the Glyph app (`glyph/`), face-enroll overlay, 60 Hz minimum refresh, stock C5.0 audio stack (HAL, PAL, AGM) and configs, so the aw882xx amps get Awinic speaker protection, stock Nothing Camera with its camera HAL, policy and props, the Updater's address |
| vendor/nothing/frogger | System-side blobs from stock B4.1 (telephony, IMS, QCC, Miracast) in place of the Android 17 ones; stock C5.0 audio HAL/PAL/AGM blobs; Nothing Camera, its camera HAL, postproc and ArcSoft algorithm libs; memory size fixes in five blobs (codec services, audio mixer plugin, video-call library, `sltntc`) that overflowed with Android 16's larger classes |
| hardware/nothing | `libdmabufheap` and `libcxx` shims for the B4.1 blobs |
| kernel/nothing/sm7635 | `vendor/frogger.config` fragment (frogger audio dailinks); Android common kernel merges: `ASB-2026-12-07_14-6.1`, then `android14-6.1` up to 6.1.195 |
| kernel/nothing/sm7635-modules | Build fixes for aw882xx, video, qcacld-3.0 and touch drivers, including qcacld-3.0 support for the 6.1.195 cfg80211 API. Sync it together with the kernel |
| frameworks/base | Default minimum refresh rate of 60 Hz. The panel treats 30 Hz as always-on display, which makes brightness flash. Option to hide quick settings on a secure lock screen. |
| frameworks/av | `IOfflineProcService` (`media.offline`), the offline post-processing service Nothing Camera uses |
| packages/apps/Glimpse | Handles the camera review intent, and shows a photo that's still processing instead of closing |
| packages/apps/Settings | `config_face_enroll_hal_preview`: the face HAL draws the enrollment preview, because it needs the front camera itself; toggle to hide quick settings when locked |

[`patches/`](patches) holds small fixes for repos that aren't forked:
- `vendor_available` on skia, XMP-Toolkit-SDK and google-highway
- A renamed IPA kernel-headers module in qcom-caf
- Updater: falls back to IPv4 within seconds when a network's IPv6 is broken, treats a missing update list as no updates, and always shows an update it has just found

[`docs/BUILD_NOTES.md`](docs/BUILD_NOTES.md) is the full working log.

## Building

You need about 400 GB of disk space and at least 32 GB of RAM.

```bash
mkdir lineage-23.2 && cd lineage-23.2
repo init -u https://github.com/LineageOS/android.git -b lineage-23.2 --git-lfs
git clone https://github.com/justjoshin78/frogger-lineage ../frogger-lineage
mkdir -p .repo/local_manifests
cp ../frogger-lineage/local_manifests/frogger.xml .repo/local_manifests/
repo sync -c -j8
../frogger-lineage/apply-patches.sh .
```

If you're updating a tree synced before December 2026, `repo sync` may stop with `--force-sync not enabled`. LineageOS
moved these repos from AOSP to its own forks. Force only these, then run the normal sync again. `--force-sync` can
discard local git data in the repos it's given, so save any work you have in them first:

```bash
repo sync -c --force-sync external/aac external/hplip external/tremolo \
    packages/modules/CellBroadcastService packages/modules/CrashRecovery packages/modules/NeuralNetworks \
    packages/modules/Telephony packages/services/Iwlan system/apex system/gsid system/keymint trusty/user/base
```

### Signing keys

Builds should be signed with your own keys. Otherwise Trust warns about public test keys, and anyone could
sign an update your phone would accept. Generate a set once with `development/tools/make_key`:
- releasekey, platform, shared, media, networkstack, sdk_sandbox, bluetooth, nfc and testkey
- Put them in `vendor/lineage-priv/keys/`.
- Back them up, and never commit them anywhere.

Then create `vendor/lineage-priv/keys/keys.mk`:

```make
PRODUCT_DEFAULT_DEV_CERTIFICATE := vendor/lineage-priv/keys/releasekey
PRODUCT_MAINLINE_BLUETOOTH_SEPOLICY_DEV_CERTIFICATES := vendor/lineage-priv/keys
```

You need the second line. Without it, SELinux expects the AOSP test Bluetooth key, and Bluetooth crashes on start.

Also add a `BUILD.bazel` file next to the keys:

```
filegroup(name = "android_certificate_directory", srcs = glob(["*.pk8", "*.pem"]), visibility = ["//visibility:public"])
```

### Build

```bash
LINEAGE_TOP=$PWD ../frogger-lineage/build_frogger.sh bacon
```

The zip is written to `out/target/product/frogger/lineage-23.2-<date>-UNOFFICIAL-frogger.zip`.

### Differential updates

[`frogger_ota.py`](frogger_ota.py) keeps each build and makes a differential from the last released one, the baseline.
It needs the build's target files, so build both, then package them:

```bash
m bacon target-files-package
LINEAGE_TOP=$PWD ../frogger-lineage/frogger_ota.py package
LINEAGE_TOP=$PWD ../frogger-lineage/frogger_ota.py verify <incremental>
```

Everything goes in `../ota-baselines/<incremental>/`, about 7 GB a build. The first build becomes the baseline.
`verify` rebuilds every partition from the baseline and the differential, and compares it with the new build.

To release a build:
1. Run `frogger_ota.py release <incremental> <release tag>`. It writes the Updater's lists in `ota/` and makes this
   build the next baseline. Do this for the first baseline too.
2. Publish the GitHub release with that tag. Attach the full zip parts, `recovery.img` and the differential, and don't
   rename the differential.
3. Push the `ota/` lists last, because phones see the update as soon as they're on `main`.

Never lose the baseline's `target_files.zip`, or the next differential can't be made. If you use your own fork, change
`RELEASES` in the script and `lineage.updater.uri` in the device tree's `product.prop`.

Host notes:
- Run the build from a clean shell environment. The build script does this.
- On Arch, install `libxcrypt-compat`, because the bundled perl needs `libcrypt.so.1`.

## Flashing

The zip also flashes the stock **C5.0** firmware (abl, xbl, tz, modem, …).

From 20261205 the zip is over GitHub's 2 GB limit for release files, so releases split it into `.zip.001` and `.zip.002`. Join them before flashing with `cat file.zip.001 file.zip.002 > file.zip` (on Windows, `copy /b file.zip.001 + file.zip.002 file.zip`), and check the sha256 against `SHA256SUMS`.

### From stock Nothing OS

A factory reset is required, and it erases internal storage, so back up first.

1. In stock, remove your Google account and screen lock. Otherwise Factory Reset Protection can stay
   active after the reset.
2. Unlock the bootloader.
3. Download `recovery.img` from the same release as the zip, and flash it from the bootloader:
   `fastboot flash recovery recovery.img`. The image has no kernel of its own and uses the one in `boot`.
4. Boot into recovery: `fastboot reboot recovery`. Or power off, then hold Power and Volume Up.
5. Choose **Factory reset → Format data / factory reset**.
6. Choose **Apply update → Apply from ADB**, then run `adb sideload lineage-23.2-…-frogger.zip`.
7. Optional: sideload GApps before the first boot. Then reboot.

### Updating from an earlier build

No reset is needed, and your data is kept:

```bash
adb reboot recovery
```

Then choose **Apply update → Apply from ADB**, run `adb sideload lineage-23.2-…-frogger.zip`, and reboot.
Flashing the zip also updates LineageOS recovery.

### Updating from inside LineageOS

From 20261229-ota, builds can update from **Settings → System → System updates**. These updates are differentials: they
hold only what changed since the previous release, so they also stay under GitHub's file size limit. Install
20261229-ota or a later full zip once with `adb sideload`; the release after it is the first one the Updater can offer.

A differential installs only if the phone runs exactly the previous release with unmodified system partitions. It
refuses to install, and leaves the running system as it was, if you:
- sideloaded GApps or anything else that changes the system partitions
- patched the boot image, for example for root
- mounted a system partition read-write

The Updater still offers the update in those cases, but it can't install. Sideload the full zip instead, and then
GApps again if you use them. If you skipped a release, the Updater goes through the releases one at a time.

Release-zip signing:
- The release zips are signed with this project's own key.
- If you're coming from a build signed with other keys, recovery shows "signature verification failed" on the first flash. Choose **Yes** to install anyway.
- Moving between differently-signed builds keeps app data, but a clean install is safer.

## Credits and notice

- [LineageOS](https://lineageos.org)
- [FroggerSpace](https://github.com/FroggerSpace) for the device, kernel and vendor trees
- Nothing for the kernel source

`vendor/nothing/frogger` holds proprietary Nothing and Qualcomm binaries extracted from stock firmware.
They're redistributed only so the device can be built, and they remain the property of their owners.

Unofficial and unsupported. Use at your own risk.
