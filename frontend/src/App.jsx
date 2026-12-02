import { useEffect, useState } from "react";
import QueryWorkspace from "./QueryWorkspace.jsx";
import DemoReplay from "./DemoReplay.jsx";

export default function App() {
  const [recorded, setRecorded] = useState(window.location.hash === "#recorded-replay");
  useEffect(() => {
    const update = () => setRecorded(window.location.hash === "#recorded-replay");
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return recorded ? <DemoReplay /> : <QueryWorkspace />;
}
