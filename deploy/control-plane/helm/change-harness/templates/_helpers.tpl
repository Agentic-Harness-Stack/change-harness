{{- define "change-harness.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "change-harness.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- $name := default .Chart.Name .Values.nameOverride -}}
{{- if contains $name .Release.Name -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{- define "change-harness.labels" -}}
app.kubernetes.io/name: {{ include "change-harness.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
{{- end -}}

{{- define "change-harness.selectorLabels" -}}
app.kubernetes.io/name: {{ include "change-harness.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "change-harness.serviceAccountName" -}}
{{- if .Values.serviceAccount.create -}}
{{- default (include "change-harness.fullname" .) .Values.serviceAccount.name -}}
{{- else -}}
{{- default "default" .Values.serviceAccount.name -}}
{{- end -}}
{{- end -}}

{{/*
The one image reference shared by the Deployment and the migration Job.

A digest pin is exact; setting both a tag and a digest is refused so a release
cannot silently render a mutable tag. Without a digest the image falls back to
the chart appVersion (or an explicit tag).
*/}}
{{- define "change-harness.image" -}}
{{- $repository := required "image.repository is required" .Values.image.repository -}}
{{- $tag := .Values.image.tag -}}
{{- $digest := .Values.image.digest -}}
{{- if $digest -}}
{{- if $tag -}}
{{- fail "image.tag and image.digest are mutually exclusive; pin the image by exactly one of them" -}}
{{- end -}}
{{- if not (regexMatch "^sha256:[0-9a-f]{64}$" $digest) -}}
{{- fail "image.digest must be a sha256:<64 lowercase hex characters> digest" -}}
{{- end -}}
{{- printf "%s@%s" $repository $digest -}}
{{- else -}}
{{- printf "%s:%s" $repository (default .Chart.AppVersion $tag) -}}
{{- end -}}
{{- end -}}

{{/* State volume shared by the Deployment and the migration Job. */}}
{{- define "change-harness.stateVolume" -}}
{{- if .Values.persistence.enabled }}
persistentVolumeClaim:
  claimName: {{ .Values.persistence.existingClaim | default (include "change-harness.fullname" .) }}
{{- else }}
emptyDir:
  sizeLimit: {{ .Values.persistence.size }}
{{- end }}
{{- end -}}
