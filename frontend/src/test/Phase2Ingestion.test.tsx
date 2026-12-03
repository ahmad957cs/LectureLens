import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";

function jsonResponse(data: unknown, status = 200) {
  return Promise.resolve(
    new Response(JSON.stringify({ data }), {
      status,
      headers: { "Content-Type": "application/json" },
    })
  );
}

function errorResponse(code: string, message: string, status = 409) {
  return Promise.resolve(
    new Response(JSON.stringify({ error: { code, message } }), {
      status,
      headers: { "Content-Type": "application/json" },
    })
  );
}

describe("LectureLens Phase 2 Ingestion & Provenance UI", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const url = typeof input === "string" ? input : input.toString();
        const method = init?.method ?? "GET";

        if (url === "/api/health") {
          return jsonResponse({
            status: "ok",
            service: "lecturelens-backend",
            phase: 2,
            fts5_supported: true,
          });
        }
        if (url === "/api/courses/1") {
          return jsonResponse({
            id: 1,
            title: "Operating Systems",
            code: "CS301",
            description: "Memory and concurrency",
            lecture_count: 1,
            created_at: "2026-12-01T00:00:00Z",
            updated_at: "2026-12-01T00:00:00Z",
          });
        }
        if (url === "/api/courses/1/lectures") {
          return jsonResponse([
            {
              id: 10,
              course_id: 1,
              title: "Week 1: Paging",
              order_index: 1,
              description: null,
              material_count: 1,
              created_at: "2026-12-01T00:00:00Z",
            },
          ]);
        }
        if (url === "/api/lectures/10/materials" && method === "GET") {
          return jsonResponse([
            {
              id: 100,
              lecture_id: 10,
              filename: "slides_w1.pdf",
              file_sha256: "abcdef1234567890abcdef1234567890",
              file_size_bytes: 20480,
              modality: "pdf",
              mime_type: "application/pdf",
              status: "ready",
              error_message: null,
              metadata: {
                segment_count: 2,
                warnings: [
                  "Tesseract OCR unavailable or disabled; scanned/low-text PDF pages [2] were flagged needs_ocr=true.",
                ],
              },
              latest_job: {
                id: 50,
                course_id: 1,
                material_id: 100,
                job_type: "ingest_material",
                status: "completed",
                current_stage: "completed",
                progress_pct: 100,
                retry_count: 0,
                max_retries: 2,
                log: {},
                error_message: null,
                started_at: null,
                finished_at: null,
                created_at: null,
              },
              created_at: "2026-12-01T00:00:00Z",
            },
          ]);
        }
        if (url === "/api/lectures/10/materials" && method === "POST") {
          return errorResponse(
            "DUPLICATE_MATERIAL",
            "Duplicate file detected: 'slides_w1.pdf' with identical SHA-256 already exists in this lecture.",
            409
          );
        }
        if (url === "/api/materials/100/segments") {
          return jsonResponse([
            {
              id: 1,
              material_id: 100,
              segment_index: 0,
              page_number: 1,
              section_path: null,
              paragraph_index: null,
              start_time_sec: null,
              end_time_sec: null,
              extraction_method: "pymupdf",
              needs_ocr: false,
              confidence: null,
              raw_text: "Virtual addresses are translated by the MMU.",
            },
            {
              id: 2,
              material_id: 100,
              segment_index: 1,
              page_number: 2,
              section_path: null,
              paragraph_index: null,
              start_time_sec: null,
              end_time_sec: null,
              extraction_method: "pymupdf",
              needs_ocr: true,
              confidence: null,
              raw_text: "",
            },
          ]);
        }
        return jsonResponse({}, 404);
      })
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders ingested material warnings and opens provenance viewer", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter
        initialEntries={["/courses/1"]}
        future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
      >
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByText("slides_w1.pdf")).toBeInTheDocument();
    expect(screen.getByText(/Tesseract OCR unavailable/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Inspect Provenance/i }));

    expect(
      await screen.findByText("Virtual addresses are translated by the MMU.")
    ).toBeInTheDocument();
    expect(screen.getByText("Page 1")).toBeInTheDocument();
    expect(screen.getByText("Needs OCR (unavailable)")).toBeInTheDocument();
  });

  it("displays server error message when duplicate upload is rejected", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter
        initialEntries={["/courses/1"]}
        future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
      >
        <AppRoutes />
      </MemoryRouter>
    );

    await screen.findByText("slides_w1.pdf");

    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    const duplicateFile = new File(["%PDF-1.4 fake"], "slides_w1.pdf", {
      type: "application/pdf",
    });
    await user.upload(fileInput, duplicateFile);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/Duplicate file detected/i);
    });
  });
});
