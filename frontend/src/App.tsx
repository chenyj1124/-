import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import AuthPages from "./features/auth/AuthPages";
import RequireAuth from "./features/auth/RequireAuth";
import ChatPage from "./features/chat/ChatPage";
import "./styles.css";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<AuthPages mode="login" />} />
        <Route path="/register" element={<AuthPages mode="register" />} />
        <Route element={<RequireAuth />}>
          <Route path="/chat" element={<ChatPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
