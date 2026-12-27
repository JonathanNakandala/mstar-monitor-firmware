//! Hooks, the event callback and the run loop.

use crate::Cpu;
use crate::hooks::{EventFn, Hook, HookAction};
use crate::memory::CpuMemory;
use emu_core::{EmuError, EmuResult};

impl Cpu {
    /// Runs `hook` when execution reaches `address` (replacing any hook there).
    pub fn add_hook(&mut self, address: u32, hook: Hook) {
        if let Some((at, touched)) = self.hook_touched.as_mut()
            && *at == address
        {
            *touched = true;
        }
        self.cache.clear();
        self.hook_filter.add(address);
        self.hooks.insert(address, hook);
    }

    /// Removes the hook at `address`, if any. A hook may remove itself.
    pub fn remove_hook(&mut self, address: u32) -> bool {
        if let Some((at, touched)) = self.hook_touched.as_mut()
            && *at == address
        {
            *touched = true;
        }
        self.cache.clear();
        self.hooks.remove(&address).is_some()
    }

    /// Whether a hook is installed at `address`. (A hook that is running right now counts as installed.)
    #[must_use]
    pub fn has_hook(&self, address: u32) -> bool {
        self.hooks.contains_key(&address) || self.hook_touched.is_some_and(|(at, t)| at == address && !t)
    }

    /// Sets the event callback called between blocks once `icount >= next_event`. While the
    /// callback runs the slot is empty, so it is not re-entered; it is put back afterwards unless it set another.
    pub fn set_event(&mut self, event: Option<EventFn>) {
        self.event_touched = true;
        self.event = event;
    }

    /// Calls the hook at `pc`, if any: `Ok(None)` when there is none.
    ///
    /// # Errors
    /// Whatever the hook returns.
    pub fn run_hook(&mut self, mem: &mut dyn CpuMemory, pc: u32) -> EmuResult<Option<HookAction>> {
        if !self.hook_filter.maybe(pc) {
            return Ok(None);
        }
        let Some(mut hook) = self.hooks.remove(&pc) else { return Ok(None) };
        let saved = self.hook_touched.replace((pc, false));
        let result = hook(self, mem);
        let touched = self.hook_touched.take().is_some_and(|(_, t)| t);
        self.hook_touched = saved;
        if !touched {
            self.hooks.insert(pc, hook);
        }
        result.map(Some)
    }

    fn run_event(&mut self, mem: &mut dyn CpuMemory) -> EmuResult<()> {
        let Some(mut event) = self.event.take() else { return Ok(()) };
        self.event_touched = false;
        let result = event(self, mem);
        if !self.event_touched {
            self.event = Some(event);
        }
        result
    }

    /// Runs until `pc` is in `stop` (returned; the starting `pc` does not count) or a hook returns [`HookAction::Stop`]
    /// (returns that pc). Per loop pass: the event callback if due, the stop test, the hook at
    /// `pc`, then one [`Cpu::step_block`].
    ///
    /// # Errors
    /// `Stuck` if more than `limit` instructions run without a stop, plus any error of a block, hook or event.
    pub fn run_until(&mut self, mem: &mut dyn CpuMemory, stop: &[u32], limit: u64) -> EmuResult<u32> {
        let budget = self.icount.saturating_add(limit);
        let mut first = true;
        loop {
            if self.event.is_some() && self.icount >= self.next_event {
                self.run_event(mem)?;
            }
            let pc = self.pc;
            if !first && stop.contains(&pc) {
                return Ok(pc);
            }
            first = false;
            match self.run_hook(mem, pc)? {
                Some(HookAction::Stop) => return Ok(pc),
                Some(HookAction::Goto(next)) => {
                    self.pc = next;
                    if next != pc {
                        continue;
                    }
                }
                Some(HookAction::Run) | None => {}
            }
            self.step_block(mem)?;
            if self.icount > budget {
                let wanted: Vec<String> = stop.iter().map(|a| format!("{a:#x}")).collect();
                return Err(EmuError::Stuck(format!(
                    "{limit} instructions without reaching {wanted:?}; pc {:#x}",
                    self.pc
                )));
            }
        }
    }

    /// The nested loop of the tick handler: runs hooks and blocks until `pc == return_pc`, no events, at most `budget`
    /// more instructions. A hook may redirect with [`HookAction::Goto`]; `Stop` is an error.
    ///
    /// # Errors
    /// `Stuck` when the budget runs out or a hook stops; any error of a block or hook.
    pub fn run_nested(&mut self, mem: &mut dyn CpuMemory, return_pc: u32, budget: u64) -> EmuResult<()> {
        let limit = self.icount.saturating_add(budget);
        while self.pc != return_pc {
            let pc = self.pc;
            match self.run_hook(mem, pc)? {
                Some(HookAction::Stop) => return Err(EmuError::Stuck(format!("a hook stopped the run at {pc:#x}"))),
                Some(HookAction::Goto(next)) if next != pc => {
                    self.pc = next;
                    continue;
                }
                _ => {}
            }
            self.step_block(mem)?;
            if self.icount > limit {
                return Err(EmuError::Stuck(format!("the nested run did not reach {return_pc:#x}")));
            }
        }
        Ok(())
    }
}
