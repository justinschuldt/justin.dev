{{- /* A post as plain Markdown, for agents and LLM crawlers (output format "markdown", see hugo.yaml).
       HTML comments are removed: Goldmark drops them from the HTML page, so they must not surface here. */ -}}
# {{ .Title }}
{{ with .Description }}
> {{ . }}
{{ end }}
- Author: {{ partial "author.html" . }}
- Published: {{ .PublishDate.Format "2006-01-02" }}
{{- if ne (.Lastmod.Format "2006-01-02") (.PublishDate.Format "2006-01-02") }}
- Updated: {{ .Lastmod.Format "2006-01-02" }}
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

{{ .RawContent | replaceRE `(?s)<!--.*?-->` "" | strings.TrimSpace }}
