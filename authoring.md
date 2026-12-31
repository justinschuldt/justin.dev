# Authoring posts

What a post should contain and how to supply it. New posts start from `archetypes/posts.md`
(`hugo new content posts/my-post.md`).

## Specifics

Name things exactly, wherever they apply:

- Product name and part number, as the vendor writes them ("Adafruit SCD-41", product 1234).
- Chip, module or board name ("ESP32-S3", "SCD41").
- The name of the Home Assistant integration, add-on, library or tool, as its own docs spell it.
- Versions the post was written and tested against (Home Assistant, ESPHome, firmware, library).
- Protocols, pins, addresses and other settings that matter ("I2C address 0x62", "GPIO 8").
- Error messages, quoted verbatim in a code block.
- File names and paths as they appear on disk (`configuration.yaml`, `/config/esphome/`).

The title names the specific hardware or software and what is done with it:
"Adafruit SCD-41 CO2 sensor with ESPHome and Home Assistant", not "Adding a CO2 sensor".
The first paragraph repeats those names in a sentence.

Link each item to its canonical page (the vendor's product page, the project's docs, the repository) and use
the item's name as the link text.

## Front matter

| Field | Required | What to write | Used for |
|---|---|---|---|
| `title` | yes | Specific, as above. | Page title, headline in structured data, link previews, `/llms.txt`. |
| `date` | yes | Publication date. | Shown on the post; `datePublished`. |
| `description` | yes | One or two sentences stating what the post covers, with the exact names. | Search engine result description, link previews, structured data, `/llms.txt`. The build check fails when it is empty. |
| `tags` | yes | One per device, chip, integration, tool or protocol. Lowercase, reuse existing tags. A new one needs an `_index.md`, see New tags and categories. | Tag pages listing every post with that tag; `keywords`. |
| `categories` | no | Broad grouping ("Hardware", "Home Assistant"). A new one needs an `_index.md`, as for tags. | Category pages; `articleSection`. |
| `series` | no | Name shared by posts that belong together. | Series pages. |
| `lastmod` | when edited | Date of the last meaningful change. | `dateModified`; "Updated" in the Markdown copy. |
| `cover.image` | no | The one picture that represents the post. File next to the post with `relative: true`, or a path under `/static`. Set `cover.alt`; `cover.caption` and `cover.shows` work as in `photos`. | Image at the top of the post, link previews, structured data. |
| `photos` | when the post has pictures | The post's own pictures, each with alt text, a caption and what it shows. See Images. | The `photo` shortcode in the body, structured data (captioned images linked to the `uses` items they show), Markdown copy. |
| `uses` | when applicable | See below. | "Uses" box at the top of the post, structured data, Markdown copy. |
| `author` | guest posts | Name, or a list of names. | Byline; `author`. |
| `schema.type` | no | A schema.org type to override the default. | `@type` of the post. Default: `BlogPosting`; `TechArticle` under `/snippets/` or when `uses` is set. |

## New tags and categories

When a post uses a tag or category for the first time, add an `_index.md` for it in the same change:

- `content/tags/<tag>/_index.md`
- `content/categories/<category>/_index.md`

The folder name is the tag or category as it appears in the URL: lowercase, with hyphens for spaces
(`home-assistant`). The leading underscore is required; it tells Hugo the file describes a list page.

```yaml
---
title: "ESPHome"
description: "Posts about ESPHome: device configurations and firmware."
---
```

| Field | Required | What to write | Used for |
|---|---|---|---|
| `title` | yes | The name with its official capitalization and spacing ("ESPHome", "PoE", "Home Assistant"). | Heading and page title of the tag or category page; the tag's label on posts and in the tag list. |
| `description` | yes | One sentence on what the posts there cover. | Shown under the heading; search engine result description. |

Without the file the page still works, but Hugo derives the title from the tag ("Esphome", "Poe") and the
description falls back to the site's. The build check does not catch this.

## `uses`: hardware, software, repositories, 3D models, links

List what the post depends on or refers to. Each entry needs a `name`; everything else is optional.

```yaml
uses:
  - kind: hardware
    name: Adafruit SCD-41 CO2 Sensor   # vendor's product name
    brand: Adafruit
    sku: "1234"                        # vendor's product or part number, quoted
    url: https://www.adafruit.com/product/1234
    primary: true                      # the post is about this item
  - kind: software
    name: ESPHome
    version: "2026.11"                 # version the post was tested with, quoted
    url: https://esphome.io
  - kind: repo
    name: my-esphome-configs
    url: https://github.com/justinschuldt/my-esphome-configs
    language: YAML
  - kind: model
    name: SCD-41 desk monitor enclosure
    url: https://www.printables.com/model/0000000
    note: lid and base, PETG, no supports
  - kind: link
    name: SCD-41 datasheet
    url: https://example.com/scd41.pdf
    note: I2C address on page 7        # short remark shown after the link
```

| `kind` | For | Extra fields |
|---|---|---|
| `hardware` | Boards, sensors, parts, tools. | `brand`, `sku` |
| `software` | Applications, integrations, add-ons, libraries. | `version` |
| `repo` | Source repositories. | `language` |
| `model` | 3D models (Printables, Thingiverse, a CAD file). | |
| `link` (default) | Datasheets, docs pages, forum threads, anything else. | |

All kinds accept `url`, `note` and `primary`. Mark the one or two items the post is about as `primary`; the
rest are recorded as mentioned.

The box is generated from this list, so the items do not need a separate parts list in the body.

## Images

Keep a post's images in a folder with the post (a page bundle), so they travel together:

```
content/posts/scd41-desk-monitor/
  index.md
  cover.jpg
  scd41-qtpy-wiring.jpg
  scd41-enclosure-assembled.jpg
  enclosure-lid-printables.png
```

**Files**

- Name the file for what it shows, using the same names as the text and `uses`
  (`scd41-qtpy-wiring.jpg`, not `IMG_4032.jpg`).
- Resize to what the page needs (about 1600 px on the long side) and keep each file well under 1 MB.
- Remove location and device metadata from photos before adding them.
- Use JPEG for photos, PNG for screenshots, diagrams and renders with text.

**In front matter**

- `cover.image` is the one picture that represents the post: the finished, assembled thing.
- `photos` lists the other pictures. Each entry:

  | Field | What to write |
  |---|---|
  | `src` | File name next to the post, or a path under `/static`. |
  | `alt` | What is in the picture, naming the parts as `uses` names them. |
  | `caption` | One sentence shown under the image. Plain text. |
  | `shows` | The `name` of the `uses` entry pictured, or a list of names. Must match an entry exactly (case is ignored); the build warns when it does not. |
  | `link` | Optional. Where the image links to when clicked, such as the model's page. |

- Anything pictured that has its own page is an entry in `uses`: each part as `hardware`, the 3D model as
  `model`, the firmware as `repo`.

```yaml
cover:
  image: cover.jpg
  relative: true
  alt: "SCD-41 desk CO2 monitor in its printed enclosure"
  shows: [Adafruit SCD-41 CO2 Sensor, SCD-41 desk monitor enclosure]
photos:
  - src: scd41-qtpy-wiring.jpg
    alt: "Adafruit SCD-41 wired to a QT Py ESP32-S3 over STEMMA QT"
    caption: "The sensor connects to the QT Py with a single STEMMA QT cable."
    shows: [Adafruit SCD-41 CO2 Sensor, Adafruit QT Py ESP32-S3]
  - src: enclosure-lid-printables.png
    alt: "Render of the snap-fit lid for the desk monitor enclosure"
    caption: "Enclosure lid, printed in PETG without supports."
    shows: SCD-41 desk monitor enclosure
    link: https://www.printables.com/model/0000000
uses:
  - kind: hardware
    name: Adafruit SCD-41 CO2 Sensor
    url: https://www.adafruit.com/product/1234
    primary: true
  - kind: hardware
    name: Adafruit QT Py ESP32-S3
    url: https://www.adafruit.com/product/5678
  - kind: model
    name: SCD-41 desk monitor enclosure
    url: https://www.printables.com/model/0000000
```

**In the body**

- Place a listed picture with the `photo` shortcode and its file name. Alt text, caption and link come from
  the `photos` entry, so they are written once:

  ```
  {{< photo "scd41-qtpy-wiring.jpg" >}}
  ```

  The build fails if the file name is not listed under `photos`.
- Put each picture directly after the paragraph or step it illustrates.
- Incidental images that need no caption or link to an item (a settings screenshot) can use plain Markdown,
  with alt text: `![Home Assistant CO2 sensor card](ha-co2-card.png)`.

## Body

- Code and configuration go in fenced blocks with a language (` ```yaml `).
- Raw HTML and HTML comments are not rendered on the page, but the Markdown copy of the post (`index.md`)
  is produced from the source: comments are removed, other raw HTML is published as written.
