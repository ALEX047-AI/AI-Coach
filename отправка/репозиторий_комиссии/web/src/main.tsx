import { render } from "preact";
import { watchDevice } from "./app/device";
import { App } from "./ui/app";
import "./ui/style.css";

watchDevice();
render(<App />, document.getElementById("app")!);
