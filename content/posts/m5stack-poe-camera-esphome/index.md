---
title: "M5Stack PoE Camera (OV2640, W5500) with ESPHome and Home Assistant"
date: 2026-12-24
draft: false
slug: m5stack-poe-camera-esphome
description: "An ESPHome 2026.12 configuration for the M5Stack PoE Camera (PoE CAM-W, U121-B), an ESP32 with OV2640 camera and W5500 Ethernet, powered via PoE and added to Home Assistant."
tags: [esp32, poe, camera, esphome, home-assistant]
categories: [Hardware]
cover:
  image: m5stack-poe-camera-cover.jpg
  relative: true
  alt: "M5Stack PoE Camera with Wi-Fi on a small tripod, its RJ45 cable running to a Ubiquiti Switch Ultra"
  caption: "The camera on its single Ethernet cable, next to the PoE switch that powers it."
  shows: [M5Stack PoE Camera with Wi-Fi (OV2640), Ubiquiti Switch Ultra]
photos:
  - src: m5stack-poe-camera-sample-frame.jpg
    alt: "Full-resolution 1600x1200 frame from the M5Stack PoE Camera showing a 3D printer in a wall niche"
    caption: "A frame from the camera at its native 1600×1200 and JPEG quality 10."
uses:
  - kind: hardware
    name: M5Stack PoE Camera with Wi-Fi (OV2640)
    brand: M5Stack
    sku: "U121-B"
    url: https://shop.m5stack.com/products/m5stack-poe-camera-with-wi-fi-ov2640?variant=43525300584705
    note: Unit PoE CAM-W; ESP32, OV2640, W5500
    primary: true
  - kind: hardware
    name: Ubiquiti Switch Ultra
    brand: Ubiquiti
    sku: "USW-Ultra"
    url: https://store.ui.com/us/en/products/usw-ultra
    note: the PoE source
  - kind: hardware
    name: M5Stack ESP32 Downloader Kit
    brand: M5Stack
    sku: "A105"
    url: https://shop.m5stack.com/products/esp32-downloader-kit
    note: programmer for the first flash
  - kind: software
    name: ESPHome
    version: "2026.12.1"
    url: https://esphome.io
  - kind: software
    name: Home Assistant
    version: "2026.12.2"
    url: https://www.home-assistant.io
  - kind: software
    name: ESPHome integration
    url: https://www.home-assistant.io/integrations/esphome/
    note: Home Assistant integration
  - kind: link
    name: Unit PoE CAM-W docs
    url: https://docs.m5stack.com/en/unit/Unit_PoE_CAM-W
    note: specifications and pin map
  - kind: link
    name: ESPHome ESP32 Camera component
    url: https://esphome.io/components/esp32_camera/
  - kind: link
    name: ESPHome Ethernet component
    url: https://esphome.io/components/ethernet/
ShowToc: true
TocOpen: false
---

The [M5Stack PoE Camera with Wi-Fi (OV2640)](https://shop.m5stack.com/products/m5stack-poe-camera-with-wi-fi-ov2640?variant=43525300584705)
(Unit PoE CAM-W, SKU U121-B) is an ESP32 with an OV2640 image sensor, a W5500 Ethernet chip, and PoE.
[ESPHome](https://esphome.io) connects it to [Home Assistant](https://www.home-assistant.io), power and data supplied over ethernet.

Works with Home Assistant 2026.12.2 and ESPHome 2026.12.1.

## Hardware

See M5Stack's [product page](https://shop.m5stack.com/products/m5stack-poe-camera-with-wi-fi-ov2640?variant=43525300584705), the [Unit PoE CAM-W docs](https://docs.m5stack.com/en/unit/Unit_PoE_CAM-W), and the [Pinout docs](https://docs.m5stack.com/en/unit/Unit_PoE_CAM#pinmap):

| Part | Specification |
|---|---|
| MCU | ESP32-D0WDQ6-V3 |
| Image sensor | OV2640, 2 MP |
| Ethernet chip | W5500 |
| Flash | 16 MB |
| PSRAM | 8 MB |
| Power | PoE, IEEE 802.3af, 6 W maximum |


## First flash

An external ESP32 programmer is required. M5Stack sells [ESP32 Downloader Kit](https://shop.m5stack.com/products/esp32-downloader-kit) (SKU A105) which fits into the headers on the back of the enclosure. After that, ESPHome updates the camera over the network.

## ESPHome configuration notes

The full config is at the end.

### JPEG buffer

```yaml
    sdkconfig_options:
      CONFIG_CAMERA_JPEG_MODE_FRAME_SIZE_CUSTOM: y
      CONFIG_CAMERA_JPEG_MODE_FRAME_SIZE: "524288"
```

The camera driver sizes its JPEG buffer at width × height / 5, which is 384 KB at 1600×1200. Noisy low-light frames
at high quality can exceed that, and the driver then drops the frame with:

```text
cam_hal: FB-OVF
```

`CONFIG_CAMERA_JPEG_MODE_FRAME_SIZE: "524288"` (512 KB) gives the frames headroom, and the 8 MB PSRAM is plenty to hold it.



### Ethernet (W5500)

```yaml
ethernet:
  type: W5500
  clk_pin: GPIO23
  mosi_pin: GPIO13
  miso_pin: GPIO38
  cs_pin: GPIO4
  polling_interval: 10ms
  clock_speed: 20MHz
```

SPI pins as defined in [M5Stack's pin map](https://docs.m5stack.com/en/unit/Unit_PoE_CAM#pinmap) (SCLK G23, MOSI G13, MISO G38, CS G4). The board has no W5500
interrupt line, polling is required.

### Camera bus (SCCB)

```yaml
i2c:
  id: i2c_cam
  sda: GPIO14
  scl: GPIO12
```

The OV2640 is configured over SCCB, which ESPHome drives as I²C. The `id` defined here is referenced from the
camera by `i2c_id`.

### Camera

```yaml
esp32_camera:
  external_clock:
    pin: GPIO27
    frequency: 10MHz
  resolution: 1600x1200
  jpeg_quality: 12
  frame_buffer_count: 1
  max_framerate: 5 fps
  idle_framerate: 0.1 fps
  agc_gain_ceiling: 8X
  vertical_flip: ${vertical_flip}
  horizontal_mirror: ${horizontal_mirror}
```

- **10 MHz XCLK** halves the sensor's readout rate. Allows a longer exposure for better low-light frames,
  camera runs cooler, but reduces max frame. Helps prevent overheating.
- **1600×1200** is the OV2640's native resolution. Lower resolutions (eg. 1024×768) will be read out at the sensor's
  native 1600×1200 and downscaled, so no reason to lower it for performance/heat.
- **`jpeg_quality: 12`**, on a scale from 6 (best) to 63 (worst). Better quality takes longer to render,
  can bog down the device's API responses.
- **One frame buffer**: the driver only captures when frames are requested (something is viewing in HA),
  instead of streaming continuously into PSRAM. 
- **5 fps** at most, and **0.1 fps** (one frame every 10 seconds) when idle.
- **`agc_gain_ceiling: 8X`**: this option is similar to max ISO. The default ceiling is 2X, which offers poor
  low-light performance.
- **Orientation** `false`, `false` for normal device position - RJ45 jack pointing down.

### Camera web server, not needed for streaming to Home Assistant

```yaml
# Serves the camera stream to the local network, unauthenticated.
# esp32_camera_web_server:
#   - port: 8080
#     mode: stream
#   - port: 8081
#     mode: snapshot
```

Serve the stream and snapshots over HTTP to the local network. Not needed for sending the camera stream to Home Assistant.
Maybe helpful when tuning image settings.


{{< photo "m5stack-poe-camera-sample-frame.jpg" >}}

## Full configuration


```yaml
substitutions:
  name: poe-camera
  friendly_name: PoE Camera
  camera_name: Camera
  static_ip: 192.0.2.10
  # Orientation
  vertical_flip: "false"
  horizontal_mirror: "false"

esphome:
  name: ${name}
  friendly_name: ${friendly_name}

# M5Stack PoE Camera with Wi-Fi (OV2640). SKU: U121-B
# ESP32-D0WDQ6-V3 (rev 3.1) | 8MB PSRAM | 16MB flash | W5500 Ethernet | OV2640 2MP (1600x1200 native)
# https://shop.m5stack.com/products/m5stack-poe-camera-with-wi-fi-ov2640?variant=43525300584705
# https://docs.m5stack.com/en/unit/Unit_PoE_CAM-W
esp32:
  board: m5stack-core-esp32-16M
  flash_size: 16MB
  flash_frequency: 80MHZ
  framework:
    type: esp-idf
    advanced:
      minimum_chip_revision: "3.1"
      # +40KB IRAM. Safe here: the device log confirms the bootloader supports it.
      sram1_as_iram: true
      flash_chip: generic
    sdkconfig_options:
      # The camera driver sizes its JPEG buffer at width*height/5 (384KB at 1600x1200).
      # Noisy night frames at high quality can exceed that (cam_hal: FB-OVF -> dropped frame),
      # so give it 512KB of headroom. PSRAM has plenty of room.
      CONFIG_CAMERA_JPEG_MODE_FRAME_SIZE_CUSTOM: y
      CONFIG_CAMERA_JPEG_MODE_FRAME_SIZE: "524288"

psram:
  mode: quad
  # ESP-IDF only allows 80MHz PSRAM with 80MHz flash.
  speed: 80MHz

logger:

api:
  encryption:
    key: !secret api_encryption_key

ota:
  - platform: esphome
    # Uploads are encrypted and authenticated with the api key above
    encryption: {}

ethernet:
  type: W5500
  clk_pin: GPIO23
  mosi_pin: GPIO13
  miso_pin: GPIO38
  cs_pin: GPIO4
  # No W5500 interrupt line on this board, so the driver polls.
  polling_interval: 10ms
  clock_speed: 20MHz
  manual_ip:
    static_ip: ${static_ip}
    gateway: 192.0.2.1
    subnet: 255.255.255.0
    dns1: 192.0.2.1

# Dedicated bus for the camera's SCCB (replaces the deprecated esp32_camera i2c_pins).
i2c:
  id: i2c_cam
  sda: GPIO14
  scl: GPIO12

esp32_camera:
  name: ${camera_name}
  external_clock:
    pin: GPIO27
    # 10MHz halves the sensor's readout rate: longer max exposure (brighter, cleaner
    # low-light frames) and less heat. Costs frame rate only.
    frequency: 10MHz
  i2c_id: i2c_cam
  data_pins: [GPIO32, GPIO35, GPIO34, GPIO5, GPIO39, GPIO18, GPIO36, GPIO19]
  vsync_pin: GPIO22
  href_pin: GPIO26
  pixel_clock_pin: GPIO21
  reset_pin: GPIO15

  # Native OV2640 resolution. 1024x768 is read out in the sensor's
  # 1600x1200 mode and downscaled, so this adds no sensor load.
  resolution: 1600x1200
  jpeg_quality: 12  # 6 = best, 63 = worst

  # One buffer: the driver only captures when a frame is wanted instead of
  # streaming continuously into PSRAM. Lower CPU/PSRAM load and heat.
  frame_buffer_count: 1
  max_framerate: 5 fps
  idle_framerate: 0.1 fps

  # Default ceiling is 2X, which is not good in low-light.
  agc_gain_ceiling: 8X

  vertical_flip: ${vertical_flip}
  horizontal_mirror: ${horizontal_mirror}

# Serves the camera stream to the local network, unauthenticated.
# esp32_camera_web_server:
#   - port: 8080
#     mode: stream
#   - port: 8081
#     mode: snapshot

binary_sensor:
  - platform: gpio
    # Side button on the housing
    pin:
      number: GPIO37
      inverted: true
    name: "Button"

# Stability diagnostics (heap, uptime, reset reason)
debug:
  update_interval: 60s

sensor:
  - platform: internal_temperature
    name: "Device temperature"
    update_interval: 60s
    entity_category: "diagnostic"
  - platform: uptime
    name: "Uptime"
  - platform: debug
    free:
      name: "Heap free"
    block:
      name: "Heap max block"

text_sensor:
  - platform: debug
    reset_reason:
      name: "Reset reason"
```
