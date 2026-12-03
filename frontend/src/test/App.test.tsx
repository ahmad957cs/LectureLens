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

describe("LectureLens Phase 1 Frontend Shell", () => {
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
            phase: 1,
            fts5_supported: true,
          });
        }
        if (url === "/api/courses" && method === "GET") {
          return jsonResponse([
            {
              id: 1,
              title: "Operating Systems",
              code: "CS301",
              description: "Processes, memory, and file systems",
              lecture_count: 2,
              created_at: "2026-12-01T00:00:00Z",
              updated_at: "2026-12-01T00:00:00Z",
            },
          ]);
        }
        if (url === "/api/courses" && method === "POST") {
          const body = JSON.parse(String(init?.body ?? "{}"));
          return jsonResponse(
            {
              id: 2,
              title: body.title,
              code: body.code ?? null,
              description: body.description ?? null,
              lecture_count: 0,
              created_at: "2026-12-01T00:00:00Z",
              updated_at: "2026-12-01T00:00:00Z",
            },
            201
          );
        }
        return jsonResponse({}, 404);
      })
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders shell status badge and existing courses", async () => {
    render(
      <MemoryRouter
        initialEntries={["/"]}
        future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
      >
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByText("Operating Systems")).toBeInTheDocument();
    expect(await screen.findByText(/Backend Online/i)).toBeInTheDocument();
  });

  it("submits new course creation form", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter
        initialEntries={["/"]}
        future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
      >
        <AppRoutes />
      </MemoryRouter>
    );

    await screen.findByText("Operating Systems");

    await user.type(screen.getByLabelText(/Course Title/i), "Distributed Systems");
    await user.type(screen.getByLabelText(/Course Code/i), "CS450");
    await user.click(screen.getByRole("button", { name: /Create Course/i }));

    await waitFor(() => {
      expect(screen.getByText("Distributed Systems")).toBeInTheDocument();
    });
  });
});
