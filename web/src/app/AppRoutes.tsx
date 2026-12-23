import { Link, Navigate, Route, Routes } from "react-router"

import { Message } from "@/components/Message"
import { ScannerPage } from "@/features/scanner/ScannerPage"

import { AppShell } from "./AppShell"
import { SECTIONS } from "./sections"

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Navigate to={SECTIONS[0].path} replace />} />
        <Route path={SECTIONS[0].path} element={<ScannerPage />} />
        <Route
          path="*"
          element={
            <Message title="There is no such page">
              <Link to="/" className="underline underline-offset-2">
                Go to the scanner
              </Link>
            </Message>
          }
        />
      </Route>
    </Routes>
  )
}
