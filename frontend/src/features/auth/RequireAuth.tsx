import { useEffect, useState } from "react";
import { Navigate, Outlet } from "react-router-dom";

import { restoreSession } from "../../api/auth";
import type { User } from "../../types";

export default function RequireAuth() {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    restoreSession().then((restored) => {
      if (!cancelled) {
        setUser(restored);
        setLoading(false);
      }
    });
    return () => {
      cancelled = true;
    };
  }, []);

  if (loading) {
    return <div className="loading">加载中…</div>;
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  return <Outlet />;
}
