import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { BookOpen, ChevronRight, FolderPlus, Trash2 } from "lucide-react";
import { api } from "../api/client";
import type { Course } from "../types/api";

export function CoursesPage() {
  const [courses, setCourses] = useState<Course[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [code, setCode] = useState("");
  const [description, setDescription] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function loadCourses() {
    try {
      setLoading(true);
      const data = await api.listCourses();
      setCourses(data);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load courses.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadCourses();
  }, []);

  async function handleCreateCourse(event: FormEvent) {
    event.preventDefault();
    if (!title.trim()) return;
    try {
      setSubmitting(true);
      setError(null);
      const created = await api.createCourse({
        title: title.trim(),
        code: code.trim() || undefined,
        description: description.trim() || undefined,
      });
      setCourses((prev) => [created, ...prev]);
      setTitle("");
      setCode("");
      setDescription("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create course.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDeleteCourse(courseId: number) {
    try {
      setError(null);
      await api.deleteCourse(courseId);
      setCourses((prev) => prev.filter((c) => c.id !== courseId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete course.");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-2 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Courses</h1>
          <p className="text-sm text-slate-600">
            Organize lecture materials into structured courses for concept extraction and gap
            diagnostics.
          </p>
        </div>
      </div>

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <FolderPlus className="h-4 w-4 text-brand-600" />
          Create New Course
        </h2>
        <form onSubmit={handleCreateCourse} className="mt-4 grid gap-3 sm:grid-cols-12">
          <div className="sm:col-span-5">
            <label htmlFor="course-title" className="mb-1 block text-xs font-medium text-slate-700">
              Course Title *
            </label>
            <input
              id="course-title"
              type="text"
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g., Operating Systems"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none focus:ring-1 focus:ring-brand-500"
            />
          </div>
          <div className="sm:col-span-3">
            <label htmlFor="course-code" className="mb-1 block text-xs font-medium text-slate-700">
              Course Code
            </label>
            <input
              id="course-code"
              type="text"
              value={code}
              onChange={(e) => setCode(e.target.value)}
              placeholder="e.g., CS301"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none focus:ring-1 focus:ring-brand-500"
            />
          </div>
          <div className="sm:col-span-4">
            <label htmlFor="course-desc" className="mb-1 block text-xs font-medium text-slate-700">
              Description
            </label>
            <input
              id="course-desc"
              type="text"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Optional summary"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-500 focus:outline-none focus:ring-1 focus:ring-brand-500"
            />
          </div>
          <div className="flex justify-end sm:col-span-12">
            <button
              type="submit"
              disabled={submitting || !title.trim()}
              className="inline-flex items-center gap-2 rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-brand-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {submitting ? "Creating..." : "Create Course"}
            </button>
          </div>
        </form>
      </section>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
        >
          {error}
        </div>
      )}

      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          Loading courses...
        </div>
      ) : courses.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center">
          <BookOpen className="mx-auto h-9 w-9 text-slate-400" />
          <h3 className="mt-3 text-sm font-semibold text-slate-900">No courses yet</h3>
          <p className="mt-1 text-sm text-slate-500">
            Create your first course above to start adding ordered lectures.
          </p>
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {courses.map((course) => (
            <article
              key={course.id}
              className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-5 shadow-sm transition hover:border-brand-200"
            >
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    {course.code && (
                      <span className="inline-block rounded bg-brand-50 px-2 py-0.5 text-xs font-semibold text-brand-700">
                        {course.code}
                      </span>
                    )}
                    <h3 className="mt-1 text-lg font-semibold text-slate-900">
                      <Link to={`/courses/${course.id}`} className="hover:text-brand-600">
                        {course.title}
                      </Link>
                    </h3>
                  </div>
                  <button
                    type="button"
                    aria-label={`Delete ${course.title}`}
                    onClick={() => void handleDeleteCourse(course.id)}
                    className="rounded-lg p-1.5 text-slate-400 transition hover:bg-rose-50 hover:text-rose-600"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
                {course.description && (
                  <p className="mt-2 text-sm text-slate-600">{course.description}</p>
                )}
              </div>

              <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3 text-xs text-slate-500">
                <span>
                  {course.lecture_count} {course.lecture_count === 1 ? "lecture" : "lectures"}
                </span>
                <Link
                  to={`/courses/${course.id}`}
                  className="inline-flex items-center gap-1 font-semibold text-brand-600 hover:text-brand-700"
                >
                  Open Workspace
                  <ChevronRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
