{{/*
Expand the name of the chart.
*/}}
{{- define "bpf-tracker.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a default fully qualified app name.
*/}}
{{- define "bpf-tracker.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{/*
Create chart name and version as used by the chart label.
*/}}
{{- define "bpf-tracker.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels
*/}}
{{- define "bpf-tracker.labels" -}}
helm.sh/chart: {{ include "bpf-tracker.chart" . }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/part-of: {{ include "bpf-tracker.name" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}

{{/*
Frontend & Backend resource fullnames and selector labels
*/}}
{{- define "bpf-tracker.frontendName" -}}
{{- printf "%s-frontend" (include "bpf-tracker.fullname" .) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "bpf-tracker.backendName" -}}
{{- printf "%s-backend" (include "bpf-tracker.fullname" .) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "bpf-tracker.frontendSelectorLabels" -}}
app.kubernetes.io/name: {{ include "bpf-tracker.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: frontend
{{- end }}

{{- define "bpf-tracker.backendSelectorLabels" -}}
app.kubernetes.io/name: {{ include "bpf-tracker.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: backend
{{- end }}

{{/*
ServiceAccount & Secret helpers
*/}}
{{- define "bpf-tracker.serviceAccountName" -}}
{{- if .Values.serviceAccount.create }}
{{- default (include "bpf-tracker.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}

{{- define "bpf-tracker.secretName" -}}
{{- if .Values.secrets.existingSecret }}
{{- .Values.secrets.existingSecret }}
{{- else }}
{{- printf "%s-secrets" (include "bpf-tracker.fullname" .) | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}

{{- define "bpf-tracker.pvcName" -}}
{{- if .Values.backend.persistence.existingClaim }}
{{- .Values.backend.persistence.existingClaim }}
{{- else }}
{{- printf "%s-data" (include "bpf-tracker.backendName" .) | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
