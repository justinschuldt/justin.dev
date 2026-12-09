{{- /* A post or page as plain Markdown, for agents and LLM crawlers (output format "markdown", see hugo.yaml).
       HTML comments are removed: Goldmark drops them from the HTML page, so they must not surface here. */ -}}
# {{ .Title }}
{{ with .Description }}
> {{ . }}
{{ end }}
- Author: {{ partial "author.html" . }}
{{- if not .Date.IsZero }}
- Published: {{ .PublishDate.Format "2006-01-02" }}
{{- if ne (.Lastmod.Format "2006-01-02") (.PublishDate.Format "2006-01-02") }}
- Updated: {{ .Lastmod.Format "2006-01-02" }}
{{- end }}
{{- end }}
{{- with .Params.tags }}
- Tags: {{ delimit . ", " }}
{{- end }}
- Canonical URL: {{ .Permalink }}
{{- with partial "_funcs/uses.html" . }}
- Uses:
{{- range $item := . }}
  - {{ .kind }}: {{ with .url }}[{{ $item.name }}]({{ . }}){{ else }}{{ .name }}{{ end }}{{ with .detail }} ({{ . }}){{ end }}{{ with .note }} — {{ . }}{{ end }}
{{- end }}
{{- end }}
{{- /* {{< photo "file" >}} calls become plain Markdown images with their caption. */ -}}
{{- $body := .RawContent | replaceRE `(?s)<!--.*?-->` "" -}}
{{- range partial "_funcs/photos.html" . -}}
  {{- $md := printf "![%s](%s)" (.alt | default .caption) .url -}}
  {{- with .caption }}{{ $md = printf "%s\n\n*%s*" $md . }}{{ end -}}
  {{- $pattern := printf `\{\{<\s*photo\s+"?%s"?\s*>\}\}` (replaceRE `([.+*?()\[\]{}|^$\\])` `\$1` .src) -}}
  {{- $body = replaceRE $pattern (replace $md "$" "$$") $body -}}
{{- end }}

{{ $body | strings.TrimSpace }}
