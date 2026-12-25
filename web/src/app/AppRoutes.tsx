import { Link, Navigate, Route, Routes } from "react-router"

import { Message } from "@/components/Message"
import { BacktestPage } from "@/features/backtest/BacktestPage"
import { ChancePage } from "@/features/chance/ChancePage"
import { CheckPage } from "@/features/check/CheckPage"
import { ScannerPage } from "@/features/scanner/ScannerPage"
import { TrackRecordPage } from "@/features/trackRecord/TrackRecordPage"

import { AppShell } from "./AppShell"
import { BACKTEST, CHANCE, CHECK, SCANNER, TRACK_RECORD } from "./sections"

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Navigate to={SCANNER.path} replace />} />
        <Route path={SCANNER.path} element={<ScannerPage />} />
        <Route path={BACKTEST.path} element={<BacktestPage />} />
        <Route path={TRACK_RECORD.path} element={<TrackRecordPage />} />
        <Route path={CHANCE.path} element={<ChancePage />} />
        <Route path={CHECK.path} element={<CheckPage />} />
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
