import { SignIn } from "./sign-in";

export default function Home() {
  return (
    <main>
      <h1>Engram</h1>
      <p>Read-only evidence API. Configure a local MCP client to search an authorized source.</p>
      <p>Ingestion and semantic retrieval are not yet available.</p>
      <SignIn />
    </main>
  );
}
