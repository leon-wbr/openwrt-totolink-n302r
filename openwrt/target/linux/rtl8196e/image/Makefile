# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk
include $(INCLUDE_DIR)/image.mk

# No package manager on the image, so its database is dead weight (29 KiB, docs/space-analysis.md). The manifest is
# written before this runs.
define Image/mkfs/squashfs
	rm -rf $(call mkfs_target_dir,$(1))/lib/apk
	$(call Image/mkfs/squashfs-common,$(1))
endef

define Build/zboot-bin
	$(TARGET_CROSS)objcopy -O binary -R .reginfo -R .note -R .comment -R .mdebug -S $@ $@.new
	mv $@.new $@
endef

# The file for the bootloader's TFTP download mode (webimg.py, copied in from the repo's tools/ by openwrt/build.sh):
# one cs6c section at 0x60000, entered at the zboot entry, with the squashfs right after the kernel on a 4 KiB step
# (mtdsplit_cs6c). The stock web upgrade refuses cs6c. The overlay lives at 0x10000 (dts), which TFTP doesn't write.
define Build/n302r-cs6c
	cp $(IMAGE_ROOTFS) $@.rootfs
	python3 $(CURDIR)/webimg.py --build-cs6c $(IMAGE_KERNEL) \
		$$($(TARGET_CROSS)readelf -h $(KDIR)/vmlinuz | awk '/Entry point/{print $$NF}') $@.rootfs $@
	rm -f $@.rootfs
endef

define Device/Default
  PROFILES := Default
  KERNEL_NAME := vmlinuz
  KERNEL := kernel-bin | zboot-bin
  IMAGES := cs6c.bin
  IMAGE/cs6c.bin := n302r-cs6c
endef

define Device/totolink_n302r-plus
  DEVICE_VENDOR := TOTOLINK
  DEVICE_MODEL := N302R Plus
endef
TARGET_DEVICES += totolink_n302r-plus

$(eval $(call BuildImage))
