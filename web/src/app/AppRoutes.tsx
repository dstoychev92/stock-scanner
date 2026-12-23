import { Link, Navigate, Route, Routes } from "react-router"

import { Message } from "@/components/Message"
import { BacktestPage } from "@/features/backtest/BacktestPage"
import { ScannerPage } from "@/features/scanner/ScannerPage"

import { AppShell } from "./AppShell"
import { BACKTEST, SCANNER } from "./sections"

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Navigate to={SCANNER.path} replace />} />
        <Route path={SCANNER.path} element={<ScannerPage />} />
        <Route path={BACKTEST.path} element={<BacktestPage />} />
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
