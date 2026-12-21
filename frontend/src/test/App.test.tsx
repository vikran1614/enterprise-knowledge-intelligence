import { describe, it, expect } from "vitest";
import { render, fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider } from "../lib/auth";
import { LoginPage } from "../pages/LoginPage";
import { StatusBadge, SensitivityBadge, VerificationBadge } from "../components/Badges";

describe("UI Components & Login Flow", () => {
  it("renders status, sensitivity, and verification badges", () => {
    const { getByText } = render(
      <div>
        <StatusBadge status="Indexed" />
        <SensitivityBadge level="Restricted" />
        <VerificationBadge status="Verified" confidence={0.94} />
      </div>
    );
    expect(getByText("Indexed")).toBeInTheDocument();
    expect(getByText("Restricted")).toBeInTheDocument();
    expect(getByText(/Verified 94%/)).toBeInTheDocument();
  });

  it("renders LoginPage with quick demo accounts", () => {
    const { getByText, getByDisplayValue } = render(
      <MemoryRouter>
        <AuthProvider>
          <LoginPage />
        </AuthProvider>
      </MemoryRouter>
    );
    expect(getByText("Enterprise Knowledge Intelligence")).toBeInTheDocument();
    fireEvent.click(getByText("Guest"));
    expect(getByDisplayValue("guest@demo.com")).toBeInTheDocument();
  });
});
