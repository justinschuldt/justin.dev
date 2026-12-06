---
title: "{{ replace .File.ContentBaseName "-" " " | title }}"
date: {{ .Date }}
draft: true
# One or two sentences saying what the post is about. Search engines show it as the result snippet; it is also
# the link-preview text, the JSON-LD description and the line in /llms.txt. Left empty, the opening of the
# post is used instead.
description: ""
tags: []        # JSON-LD keywords, article:tag
categories: []  # JSON-LD articleSection
series: []
# lastmod: 2026-01-31    # set after a meaningful edit; becomes dateModified (defaults to date)
# cover:
#   image: cover.jpg     # the post's image for search results and link previews. Either a file next to the
#   relative: true       # post (page bundle, keep `relative: true`) or a path under /static (drop `relative`).
#   alt: ""
# schema:
#   type: TechArticle    # schema.org type; default is BlogPosting (TechArticle under /snippets/)
# author: "Someone Else" # only for guest posts; default is the site owner
ShowToc: true
TocOpen: false
---
