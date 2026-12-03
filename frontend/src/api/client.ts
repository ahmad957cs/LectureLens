import type {
  ApiErrorBody,
  ApiResponse,
  CapabilitiesData,
  Course,
  DocumentSegment,
  HealthData,
  IngestionJob,
  Learner,
  Lecture,
  Material,
} from "../types/api";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const isFormData = init?.body instanceof FormData;
  const response = await fetch(path, {
    ...init,
    headers: {
      ...(isFormData ? {} : { "Content-Type": "application/json" }),
      ...(init?.headers ?? {}),
    },
  });

  const json = (await response.json().catch(() => null)) as
    | ApiResponse<T>
    | ApiErrorBody
    | null;

  if (!response.ok) {
    const message =
      json && "error" in json ? json.error.message : `Request failed (${response.status})`;
    throw new Error(message);
  }

  if (!json || !("data" in json)) {
    throw new Error("Malformed API response envelope.");
  }

  return json.data;
}

export const api = {
  getHealth: () => request<HealthData>("/api/health"),
  getCapabilities: () => request<CapabilitiesData>("/api/capabilities"),
  listLearners: () => request<Learner[]>("/api/learners"),

  listCourses: () => request<Course[]>("/api/courses"),
  getCourse: (courseId: number) => request<Course>(`/api/courses/${courseId}`),
  createCourse: (payload: { title: string; code?: string; description?: string }) =>
    request<Course>("/api/courses", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateCourse: (
    courseId: number,
    payload: { title?: string; code?: string; description?: string }
  ) =>
    request<Course>(`/api/courses/${courseId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteCourse: (courseId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/courses/${courseId}`, {
      method: "DELETE",
    }),

  listLectures: (courseId: number) =>
    request<Lecture[]>(`/api/courses/${courseId}/lectures`),
  createLecture: (
    courseId: number,
    payload: { title: string; order_index?: number; description?: string }
  ) =>
    request<Lecture>(`/api/courses/${courseId}/lectures`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateLecture: (
    lectureId: number,
    payload: { title?: string; order_index?: number; description?: string }
  ) =>
    request<Lecture>(`/api/lectures/${lectureId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteLecture: (lectureId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/lectures/${lectureId}`, {
      method: "DELETE",
    }),

  listMaterials: (lectureId: number) =>
    request<Material[]>(`/api/lectures/${lectureId}/materials`),
  uploadMaterial: (lectureId: number, file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    return request<{ material: Material; job: IngestionJob }>(
      `/api/lectures/${lectureId}/materials`,
      {
        method: "POST",
        body: formData,
      }
    );
  },
  getMaterial: (materialId: number) =>
    request<Material>(`/api/materials/${materialId}`),
  listMaterialSegments: (materialId: number) =>
    request<DocumentSegment[]>(`/api/materials/${materialId}/segments`),
  deleteMaterial: (materialId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/materials/${materialId}`, {
      method: "DELETE",
    }),

  getJob: (jobId: number) => request<IngestionJob>(`/api/jobs/${jobId}`),
  retryJob: (jobId: number) =>
    request<IngestionJob>(`/api/jobs/${jobId}/retry`, { method: "POST" }),
};
