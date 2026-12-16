// A mounted page may return a selector to handle detail links without losing filters.
// Imported modules cannot be cancelled. Check ownership again when they resolve.
export function createNavigator(mount, onError) {
  let current;
  return async function navigate(target) {
    if (current?.page !== target.page || !current.select) {
      current?.controller.abort();
      current = {page: target.page, controller: new AbortController()};
    }
    const entry = current;
    const {signal} = entry.controller;
    try {
      if (!entry.select) {
        const select = await mount(target, signal);
        if (signal.aborted) return;
        entry.select = select;
      }
      entry.select?.(target);
    } catch (error) {
      if (signal.aborted) return;
      entry.controller.abort();
      current = null;
      onError(target, error);
    }
  };
}
