# Standalone SourAppleOS for RG35XX Pro

The current download is a MustardOS update that targets the RG35XX Pro and its H700 board. The launcher library loads into the MustardOS frontend, and the app scripts call its services and use its filesystem conventions. An independently bootable SourAppleOS image needs its own build and startup path.

## Board support

The installed system reports AArch64 Linux 4.9.170. Its vendor device tree identifies the H700 family as `sun50iw9`, with compatible strings `allwinner,h616` and `arm,sun50iw9p1`. The upstream Linux Allwinner tree checked for this audit includes device trees for the RG35XX 2024, H, Plus, and SP. [Linux Allwinner device trees](https://github.com/torvalds/linux/tree/master/arch/arm64/boot/dts/allwinner)

The first candidate for a modern kernel is the Pro target maintained by nuubOS. Its maintainers report hardware testing on the Pro and list the newer backlight driver separately as untested. Use its Buildroot board support as the kernel, device tree and bootloader reference, with license and source notices retained for any imported changes. KNULLI and BaseOS also publish Pro-specific vendor-kernel builds for comparison. BaseOS can launch a separately supplied AArch64 frontend, which offers a way to exercise a standalone SourAppleOS session without MustardOS services before changing kernels. [nuubOS device support](https://github.com/baf93/nuubOS#supported-devices) · [KNULLI Pro release](https://github.com/knulli-cfw/knulli-linux/releases) · [BaseOS frontend entry point](https://github.com/pvaibhav/BaseOS#frontends)

Build a separate test card image with a redistributable H700 bootloader, a Pro-compatible kernel and device tree, and a minimal AArch64 userspace. Boot first with a recovery console and confirm the panel, controls, GPU, audio, AXP2202 fuel gauge and charger, suspend and wake, Wi-Fi, Bluetooth, USB host, and both SD slots. Use a spare card for this work to preserve the current installation.

## Userspace and packaging

Build the SourAppleOS launcher as the session entry point. Replace the current frontend preload and muOS service calls with a small session supervisor that owns input routing, audio startup, game and app processes, and safe shutdown. The SDL2/Python screens, assets, ROM browser, Icarus transport, and thumbnail pipeline can then be packaged against the new userspace. Keep storage layout and import tools compatible with the user's existing ROMs and saves.

Publish a compressed flashable image only after boot and recovery complete on the RG35XX Pro. Include its SHA-256, versioned build inputs, and corresponding source and notices. Current repository builds and downloads remain update packages.
