import { Link, Navigate, Route, Routes } from "react-router"

import { Message } from "@/components/Message"
import { AlertsPage } from "@/features/alerts/AlertsPage"
import { BacktestPage } from "@/features/backtest/BacktestPage"
import { ChancePage } from "@/features/chance/ChancePage"
import { CheckPage } from "@/features/check/CheckPage"
import { LearningPage } from "@/features/learning/LearningPage"
import { PortfolioPage } from "@/features/portfolio/PortfolioPage"
import { PositionPage } from "@/features/portfolio/PositionPage"
import { ScannerPage } from "@/features/scanner/ScannerPage"
import { TrackRecordPage } from "@/features/trackRecord/TrackRecordPage"

import { AppShell } from "./AppShell"
import {
  ALERTS,
  BACKTEST,
  CHANCE,
  CHECK,
  LEARNING,
  PORTFOLIO,
  POSITION,
  SCANNER,
  TRACK_RECORD,
} from "./sections"

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Navigate to={SCANNER.path} replace />} />
        <Route path={SCANNER.path} element={<ScannerPage />} />
        <Route path={PORTFOLIO.path} element={<PortfolioPage />} />
        <Route path={POSITION.path} element={<PositionPage />} />
        <Route path={ALERTS.path} element={<AlertsPage />} />
        <Route path={BACKTEST.path} element={<BacktestPage />} />
        <Route path={TRACK_RECORD.path} element={<TrackRecordPage />} />
        <Route path={LEARNING.path} element={<LearningPage />} />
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
