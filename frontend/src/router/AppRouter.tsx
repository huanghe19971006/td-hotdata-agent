import { Route, Switch } from "wouter";
import type React from "react";
import { ProductionPage } from "../pages/ProductionPage";
import type { AppState } from "../types/index";

export function AppRouter({
  state,
  setState,
}: {
  state: AppState;
  setState: React.Dispatch<React.SetStateAction<AppState>>;
}) {
  return (
    <Switch>
      <Route path="/"><ProductionPage state={state} setState={setState} /></Route>
      <Route path="/prompts"><ProductionPage state={state} setState={setState} /></Route>
      <Route path="/gallery"><ProductionPage state={state} setState={setState} /></Route>
      <Route><div className="page"><div className="card">页面不存在</div></div></Route>
    </Switch>
  );
}
