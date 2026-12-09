(() => {
  const React = window.__HERMES_PLUGIN_SDK__.React;
  function Cockpit() {
    return React.createElement("a", {href: "http://127.0.0.1:8765/", target: "_blank", rel: "noopener"}, "Open Enforcer Harness");
  }
  window.__HERMES_PLUGINS__.register("eh-cockpit", Cockpit);
})();
