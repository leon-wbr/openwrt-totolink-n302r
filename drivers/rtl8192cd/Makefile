# SPDX-License-Identifier: GPL-2.0-only
# rtl8192cd for Linux 6.18, out of tree: RTL8192E (WlanHAL 8192EE) on the RTL8196E's PCIe lane, 2.4 GHz, wireless
# extensions and the driver's own WPA2-PSK. build.sh runs this in the toolchain image: make KDIR=<6.18 tree>.
KDIR ?= /w/kernel/linux-6.18.66

ifneq ($(KERNELRELEASE),)
# The Realtek kernel's Kconfig switches for this build, defined as they would be in its autoconf.h.
RTL_CONFIG := RTL8192CD_MODULE RTL_8196E RTL_819X PCI_HCI USE_PCIE_SLOT_0 SLOT_0_8192EE BAND_2G_ON_WLAN0 \
	WLAN_HAL WLAN_HAL_88XX WLAN_HAL_8192EE RTL_ODM_WLAN_DRIVER WRT_BARRIER_BREAKER \
	WIRELESS_LAN_MODULE RTL_NO_BR_SHORTCUT AUTO_PCIE_PHY_SCAN RTL_SDRAM_GE_32M SLOT_0_TX_BEAMFORMING
ccflags-y += -include $(src)/rtl_compat.h $(foreach c,$(RTL_CONFIG),-DCONFIG_$(c)=1) -DDM_ODM_SUPPORT_TYPE=0x01 -D'SVN_REV=""' \
	-I$(src)/include -I$(src) -I$(src)/phydm -I$(src)/WlanHAL/HalMac88XX -I$(src)/WlanHAL -I$(src)/WlanHAL/Include -I$(src)/WlanHAL/HalHeader \
	-I$(src)/WlanHAL/RTL88XX -I$(src)/WlanHAL/RTL88XX/RTL8192E -I$(src)/WlanHAL/RTL88XX/RTL8192E/RTL8192EE

# M5: in the kernel tree as drivers/net/rtl8192cd (CONFIG_RTL8192CD=y, openwrt/build.sh), else the module as before
obj-$(or $(CONFIG_RTL8192CD),m) := 8192cd.o
# built in, its global hmac_sha1 meets lib/crypto/sha1.c's (CRYPTO_LIB_SHA1)
ccflags-y += -Wno-error -Dhmac_sha1=rtl8192cd_hmac_sha1
8192cd-y := rtl_compat.o 8192cd_tx.o 8192cd_rx.o 8192cd_osdep.o 8192cd_sme.o 8192cd_util.o 8192cd_hw.o 8192cd_security.o \
	8192cd_tkip.o 8192cd_aes.o 8192cd_proc.o 8192cd_eeprom.o 8192cd_mp.o 8192cd_psk.o \
	8192cd_ioctl.o 1x_kmsm_aes.o 1x_kmsm_hmac.o 1x_md5c.o 1x_rc4.o 8192cd_mib.o 8192cd_dmem.o 8192cd_host.o \
	8192cd_led.o 8192cd_dfs.o 8192cd_dfs_det.o 8812_vht_gen.o romeperf.o HalDMOutSrc.o Beamforming.o 8192cd_11h.o \
	EdcaTurboCheck.o \
	phydm/phydm.o phydm/phydm_dig.o phydm/phydm_edcaturbocheck.o phydm/phydm_antdiv.o \
	phydm/phydm_dynamicbbpowersaving.o phydm/phydm_pathdiv.o phydm/phydm_rainfo.o phydm/phydm_dynamictxpower.o \
	phydm/phydm_powertracking_ap.o phydm/phydm_adaptivity.o phydm/phydm_debug.o phydm/phydm_interface.o \
	phydm/phydm_hwconfig.o phydm/phydm_dfs.o phydm/halphyrf_ap.o phydm/phydm_cfotracking.o phydm/phydm_acs.o \
	phydm/phydm_adc_sampling.o phydm/phydm_ccx.o phydm/txbf/phydm_hal_txbf_api.o \
	phydm/rtl8192e/halphyrf_8192e_ap.o phydm/rtl8192e/phydm_rtl8192e.o \
	WlanHAL/HalCommon.o WlanHAL/HalCfg.o WlanHAL/HalDbgCmd.o WlanHAL/HalMacFunc.o WlanHAL/HalMacAPI.o \
	WlanHAL/RTL88XX/Hal88XXFirmware.o WlanHAL/RTL88XX/Hal88XXGen.o WlanHAL/RTL88XX/Hal88XXHWImg.o \
	WlanHAL/RTL88XX/Hal88XXIsr.o WlanHAL/RTL88XX/Hal88XXPwrSeqCmd.o WlanHAL/RTL88XX/Hal88XXRxDesc.o \
	WlanHAL/RTL88XX/Hal88XXTxDesc.o WlanHAL/RTL88XX/Hal88XXVerify.o WlanHAL/RTL88XX/Hal88XXPhyCfg.o \
	WlanHAL/RTL88XX/Hal88XXDM.o \
	WlanHAL/RTL88XX/RTL8192E/RTL8192EE/Hal8192EEGen.o WlanHAL/RTL88XX/RTL8192E/Hal8192EGen.o \
	WlanHAL/RTL88XX/RTL8192E/Hal8192EPhyCfg.o WlanHAL/RTL88XX/RTL8192E/Hal8192EPwrSeqCmd.o

# Register tables and firmware become C arrays (data_<name>.c), which Hal8192EGen.c includes.
DATA := $(patsubst $(src)/WlanHAL/Data/8192E/%,$(obj)/data_%.c,$(basename $(wildcard $(src)/WlanHAL/Data/8192E/*.txt $(src)/WlanHAL/Data/8192E/*.bin)))
$(obj)/WlanHAL/RTL88XX/RTL8192E/Hal8192EGen.o: $(DATA)
$(obj)/data_%.c: $(src)/WlanHAL/Data/8192E/%.txt
	perl $(src)/bin2c.pl $(notdir $(basename $@)) < $< > $@
$(obj)/data_%.c: $(src)/WlanHAL/Data/8192E/%.bin
	perl $(src)/bin2c.pl $(notdir $(basename $@)) < $< > $@
else
all:
	$(MAKE) -C $(KDIR) M=$(CURDIR) modules
clean:
	$(MAKE) -C $(KDIR) M=$(CURDIR) clean
endif
