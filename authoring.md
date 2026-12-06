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
| `description` | yes | One or two sentences stating what the post covers, with the exact names. | Search engine result description, link previews, structured data, `/llms.txt`. Empty falls back to the opening of the post. |
| `tags` | yes | One per device, chip, integration, tool or protocol. Lowercase, reuse existing tags. | Tag pages listing every post with that tag; `keywords`. |
| `categories` | no | Broad grouping ("Hardware", "Home Assistant"). | Category pages; `articleSection`. |
| `series` | no | Name shared by posts that belong together. | Series pages. |
| `lastmod` | when edited | Date of the last meaningful change. | `dateModified`; "Updated" in the Markdown copy. |
| `cover.image` | no | A photo or screenshot of the thing itself. File next to the post with `relative: true`, or a path under `/static`. Set `cover.alt`. | Image at the top of the post, link previews, structured data. |
| `uses` | when applicable | See below. | "Uses" box at the top of the post, structured data, Markdown copy. |
| `author` | guest posts | Name, or a list of names. | Byline; `author`. |
| `schema.type` | no | A schema.org type to override the default. | `@type` of the post. Default: `BlogPosting`; `TechArticle` under `/snippets/` or when `uses` is set. |

## `uses`: hardware, software, repositories, links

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
| `link` (default) | Datasheets, docs pages, forum threads, anything else. | |

All kinds accept `url`, `note` and `primary`. Mark the one or two items the post is about as `primary`; the
rest are recorded as mentioned.

The box is generated from this list, so the items do not need a separate parts list in the body.

## Body

- Code and configuration go in fenced blocks with a language (` ```yaml `).
- Raw HTML and HTML comments are not rendered on the page, but the Markdown copy of the post (`index.md`)
  is produced from the source: comments are removed, other raw HTML is published as written.
