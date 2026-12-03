import { FormEvent, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Layers, PlusCircle, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { LectureMaterialsPanel } from "../components/LectureMaterialsPanel";
import type { Course, Lecture } from "../types/api";

export function CourseDetailPage() {
  const { courseId } = useParams<{ courseId: string }>();
  const numericId = Number(courseId);

  const [course, setCourse] = useState<Course | null>(null);
  const [lectures, setLectures] = useState<Lecture[]>([]);
  const [selectedLectureId, setSelectedLectureId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [lectureTitle, setLectureTitle] = useState("");
  const [lectureDesc, setLectureDesc] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function refreshLectures(cid: number) {
    const lectureData = await api.listLectures(cid);
    setLectures(lectureData);
    setSelectedLectureId((prev) =>
      prev && lectureData.some((l) => l.id === prev)
        ? prev
        : lectureData[0]?.id ?? null
    );
  }

  useEffect(() => {
    if (!Number.isFinite(numericId) || numericId <= 0) {
      setError("Invalid course identifier.");
      setLoading(false);
      return;
    }

    let active = true;
    setLoading(true);
    Promise.all([api.getCourse(numericId), api.listLectures(numericId)])
      .then(([courseData, lectureData]) => {
        if (!active) return;
        setCourse(courseData);
        setLectures(lectureData);
        setSelectedLectureId(lectureData[0]?.id ?? null);
        setError(null);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [numericId]);

  async function handleAddLecture(event: FormEvent) {
    event.preventDefault();
    if (!lectureTitle.trim() || !course) return;
    try {
      setSubmitting(true);
      setError(null);
      const created = await api.createLecture(course.id, {
        title: lectureTitle.trim(),
        description: lectureDesc.trim() || undefined,
      });
      setLectures((prev) => [...prev, created]);
      setSelectedLectureId(created.id);
      setLectureTitle("");
      setLectureDesc("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create lecture.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDeleteLecture(lectureId: number) {
    try {
      await api.deleteLecture(lectureId);
      setLectures((prev) => {
        const remaining = prev.filter((l) => l.id !== lectureId);
        if (selectedLectureId === lectureId) {
          setSelectedLectureId(remaining[0]?.id ?? null);
        }
        return remaining;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete lecture.");
    }
  }

  if (loading) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
        Loading course workspace...
      </div>
    );
  }

  if (!course) {
    return (
      <div className="space-y-4">
        <Link to="/" className="inline-flex items-center gap-1.5 text-sm font-medium text-brand-600">
          <ArrowLeft className="h-4 w-4" />
          Back to Courses
        </Link>
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-6 text-sm text-rose-800">
          {error ?? "Course not found."}
        </div>
      </div>
    );
  }

  const activeLecture = lectures.find((l) => l.id === selectedLectureId) ?? null;

  return (
    <div className="space-y-6">
      <div>
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-brand-600"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to Courses
        </Link>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          {course.code && (
            <span className="rounded bg-brand-50 px-2.5 py-0.5 text-xs font-semibold text-brand-700">
              {course.code}
            </span>
          )}
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">{course.title}</h1>
        </div>
        {course.description && <p className="mt-1 text-sm text-slate-600">{course.description}</p>}
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
        >
          {error}
        </div>
      )}

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <PlusCircle className="h-4 w-4 text-brand-600" />
          Add Ordered Lecture
        </h2>
        <form onSubmit={handleAddLecture} className="mt-4 grid gap-3 sm:grid-cols-12">
          <div className="sm:col-span-5">
            <label htmlFor="lecture-title" className="mb-1 block text-xs font-medium text-slate-700">
              Lecture Title *
            </label>
            <input
              id="lecture-title"
              type="text"
              required
              value={lectureTitle}
              onChange={(e) => setLectureTitle(e.target.value)}
              placeholder="e.g., Week 1: Processes & Threads"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none focus:ring-1 focus:ring-brand-500"
            />
          </div>
          <div className="sm:col-span-5">
            <label htmlFor="lecture-desc" className="mb-1 block text-xs font-medium text-slate-700">
              Description
            </label>
            <input
              id="lecture-desc"
              type="text"
              value={lectureDesc}
              onChange={(e) => setLectureDesc(e.target.value)}
              placeholder="Optional topic notes"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none focus:ring-1 focus:ring-brand-500"
            />
          </div>
          <div className="flex items-end sm:col-span-2">
            <button
              type="submit"
              disabled={submitting || !lectureTitle.trim()}
              className="w-full rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-brand-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {submitting ? "Adding..." : "Add Lecture"}
            </button>
          </div>
        </form>
      </section>

      <div className="grid gap-6 lg:grid-cols-12">
        <section className="rounded-xl border border-slate-200 bg-white shadow-sm lg:col-span-4">
          <div className="border-b border-slate-200 px-5 py-4">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <Layers className="h-4 w-4 text-brand-600" />
              Lectures ({lectures.length})
            </h2>
          </div>

          {lectures.length === 0 ? (
            <div className="p-8 text-center text-sm text-slate-500">
              Add a lecture above to start uploading materials.
            </div>
          ) : (
            <ul className="divide-y divide-slate-100">
              {lectures.map((lecture) => {
                const isSelected = lecture.id === selectedLectureId;
                return (
                  <li
                    key={lecture.id}
                    className={`flex items-center justify-between px-4 py-3.5 transition ${
                      isSelected ? "bg-brand-50/70" : "hover:bg-slate-50"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => setSelectedLectureId(lecture.id)}
                      className="min-w-0 flex-1 text-left"
                    >
                      <div className="flex items-center gap-2.5">
                        <span
                          className={`inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
                            isSelected
                              ? "bg-brand-600 text-white"
                              : "bg-slate-100 text-slate-700"
                          }`}
                        >
                          {lecture.order_index}
                        </span>
                        <span className="truncate text-sm font-semibold text-slate-900">
                          {lecture.title}
                        </span>
                      </div>
                      <p className="mt-1 pl-8 text-xs text-slate-500">
                        {lecture.material_count}{" "}
                        {lecture.material_count === 1 ? "material" : "materials"}
                      </p>
                    </button>
                    <button
                      type="button"
                      aria-label={`Delete ${lecture.title}`}
                      onClick={() => void handleDeleteLecture(lecture.id)}
                      className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <div className="lg:col-span-8">
          {activeLecture ? (
            <LectureMaterialsPanel
              lecture={activeLecture}
              onMaterialsChanged={() => void refreshLectures(course.id)}
            />
          ) : (
            <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
              Select or create a lecture to upload and inspect multimodal materials.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
