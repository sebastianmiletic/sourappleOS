# Standalone SourAppleOS for RG35XX Pro

The current download is a MustardOS update that targets the RG35XX Pro and its H700 board. The launcher library loads into the MustardOS frontend, and the app scripts call its services and use its filesystem conventions. An independently bootable SourAppleOS image needs its own build and startup path.

## Board support

The running board uses ARM64 and an Allwinner vendor-kernel graphics stack. The upstream Linux Allwinner tree checked for this audit includes device trees for the RG35XX 2024, H, Plus, and SP. The RG35XX Pro board configuration must be sourced or brought up and validated on the physical Pro before distributing an image. [Linux Allwinner device trees](https://github.com/torvalds/linux/tree/master/arch/arm64/boot/dts/allwinner)

Build a separate test card image with a redistributable H700 bootloader, a Pro-compatible kernel and device tree, and a minimal AArch64 userspace. Boot first with a recovery console and confirm the panel, controls, GPU, audio, AXP2202 fuel gauge and charger, suspend and wake, Wi-Fi, Bluetooth, USB host, and both SD slots. Use a spare card for this work to preserve the current installation.

## Userspace and packaging

Build the SourAppleOS launcher as the session entry point. Replace the current frontend preload and muOS service calls with a small session supervisor that owns input routing, audio startup, game and app processes, and safe shutdown. The SDL2/Python screens, assets, ROM browser, Icarus transport, and thumbnail pipeline can then be packaged against the new userspace. Keep storage layout and import tools compatible with the user's existing ROMs and saves.

Publish a compressed flashable image only after boot and recovery complete on the RG35XX Pro. Include its SHA-256, versioned build inputs, and corresponding source and notices. Current repository builds and downloads remain update packages.
