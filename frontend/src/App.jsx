import React from 'react'
import { Routes, Route, NavLink } from 'react-router-dom'
import PeerReview from './pages/PeerReview'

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
                E2 Simulator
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
            Peer Review
          </NavLink>
        </nav>
      </aside>

      <main className="flex-1 overflow-hidden flex flex-col">
        <Routes>
          <Route path="/" element={<PeerReview />} />
          <Route path="/peer-review" element={<PeerReview />} />
          <Route path="*" element={<PeerReview />} />
        </Routes>
      </main>
    </div>
  )
}
