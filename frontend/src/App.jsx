import React from 'react'
import { Routes, Route, NavLink } from 'react-router-dom'
import PeerReview from './pages/PeerReview'
import PeerReviewE1 from './pages/PeerReviewE1'
import PeerReviewE3 from './pages/PeerReviewE3'

export default function App() {
  return (
    <div className="flex h-screen overflow-hidden bg-bg text-text">
      <aside className="w-56 flex flex-col border-r border-border flex-shrink-0 bg-surface">
        <div className="px-5 py-5 border-b border-border">
          <div className="flex items-center gap-2">
            <div
              className="w-7 h-7 rounded grid place-items-center text-xs font-mono font-bold"
              style={{
                background: 'linear-gradient(135deg, #6366f1, #22d3ee)',
                color: '#fff',
              }}
            >
              PR
            </div>
            <div>
              <div className="text-xs font-semibold text-text leading-none">
                LLM Peer Review
              </div>
              <div className="text-xs text-text-dim font-mono leading-none mt-0.5">
                E1 / E2 / E3 Simulator
              </div>
            </div>
          </div>
        </div>

        <nav className="flex-1 px-3 py-4 space-y-1">
          <NavLink
            to="/"
            end
            className={({ isActive }) =>
              `flex items-center gap-3 px-3 py-2 rounded-lg text-sm transition-all duration-150 ${
                isActive
                  ? 'bg-accent text-white font-medium'
                  : 'text-text-dim hover:text-text hover:bg-bg'
              }`
            }
          >
            <span className="text-base w-4 text-center">📝</span>
            E2 – Editorial (R1–R4)
          </NavLink>
          <NavLink
            to="/e1"
            className={({ isActive }) =>
              `flex items-center gap-3 px-3 py-2 rounded-lg text-sm transition-all duration-150 ${
                isActive
                  ? 'bg-accent text-white font-medium'
                  : 'text-text-dim hover:text-text hover:bg-bg'
              }`
            }
          >
            <span className="text-base w-4 text-center">✍️</span>
            E1 – Author (A1–A4)
          </NavLink>
          <NavLink
            to="/e3"
            className={({ isActive }) =>
              `flex items-center gap-3 px-3 py-2 rounded-lg text-sm transition-all duration-150 ${
                isActive
                  ? 'bg-accent text-white font-medium'
                  : 'text-text-dim hover:text-text hover:bg-bg'
              }`
            }
          >
            <span className="text-base w-4 text-center">📊</span>
            E3 – Matrix (4×4)
          </NavLink>
        </nav>
      </aside>

      <main className="flex-1 overflow-hidden flex flex-col">
        <Routes>
          <Route path="/" element={<PeerReview />} />
          <Route path="/peer-review" element={<PeerReview />} />
          <Route path="/e1" element={<PeerReviewE1 />} />
          <Route path="/e3" element={<PeerReviewE3 />} />
          <Route path="*" element={<PeerReview />} />
        </Routes>
      </main>
    </div>
  )
}
