variable "project_id" {
  description = "Existing project with the Cloud Run, IAM and Vertex AI APIs enabled."
  type        = string
}

variable "image" {
  description = "Published CLI image accessible to Cloud Run. Prefer a digest-pinned URI."
  type        = string
}

variable "region" {
  description = "Cloud Run job region."
  type        = string
  default     = "us-central1"
}

variable "location" {
  description = "Vertex AI location supporting both models."
  type        = string
  default     = "global"
}

variable "fast_model" {
  description = "Available Vertex AI model ID for coordination, analysis and drafting."
  type        = string
}

variable "plan_model" {
  description = "Available Vertex AI model ID for renewal planning."
  type        = string
}
