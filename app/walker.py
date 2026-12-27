"""Small compatibility adapter for interpolation with the current dev backend."""

from functools import wraps
import logging

import numpy as np
import pandas as pd
from randomwalks import StateDependentWalker
from randomwalks.bindings.data_structures.Kernels import kernel_array, kernel_state_value


class InterpolationWalker(StateDependentWalker):
    @wraps(StateDependentWalker.get_kernels)
    def get_kernels(self, *args, **kwargs):
        if self.animal_proc is None:
            self._process_movebank_data(create_landcover=True)
        generate = self.animal_proc.generate_state_kernels

        def usable_kernels(**options):
            # dev attempts radius inference before checking for an empty fit.
            # Drop those entries first, so modeled states remain usable.
            groups = []
            for kernels in generate(**options):
                fitted = []
                for kernel in kernels:
                    matrix = kernel_array(kernel)
                    if matrix is None or np.sum(matrix) == 0:
                        logging.warning("No usable kernel for state %r", kernel_state_value(kernel))
                        continue
                    fitted.append(kernel)
                groups.append(tuple(fitted))
            return tuple(groups)

        self.animal_proc.generate_state_kernels = usable_kernels
        try:
            return super().get_kernels(*args, **kwargs)
        finally:
            self.animal_proc.generate_state_kernels = generate

    def _StateDependentWalker__get_steps(self):
        # dev currently uses iloc[::n], omitting the final fix for some strides.
        # Keep fitting on all observations and append only the missing anchor.
        steps = super()._StateDependentWalker__get_steps()
        for trajectory in self.animal_proc.traj.trajectories:
            sampled = steps[trajectory.id]
            if len(sampled) and sampled.index[-1] != trajectory.df.index[-1]:
                sampled = pd.concat([sampled, trajectory.df.iloc[[-1]]])
                steps[trajectory.id] = sampled
                self.interpolation_point_counts[str(trajectory.id)]["interpolation"] = len(sampled)
        return steps
