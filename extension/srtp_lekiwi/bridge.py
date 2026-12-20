"""Local state-only LeKiwi ZMQ protocol over the verified Simulation adapter."""
import argparse
import json
from pathlib import Path
import time

import numpy as np
import zmq

from .simulation import ACTION_NAMES, Simulation
from .tools import tool_names


def run(output, *, cmd_port=15555, obs_port=15556, seconds=0, tool=None):
    sim = Simulation(Path(output), tool=tool)
    context = zmq.Context()
    command = context.socket(zmq.PULL)
    observation = context.socket(zmq.PUSH)
    for socket in (command, observation):
        socket.setsockopt(zmq.LINGER, 0)
        socket.setsockopt(zmq.CONFLATE, 1)
    started = last_command = time.monotonic()
    watchdog_active = False
    watchdog_stops = steps = 0
    try:
        command.bind(f'tcp://127.0.0.1:{cmd_port}')
        observation.bind(f'tcp://127.0.0.1:{obs_port}')
        while not seconds or time.monotonic() - started < seconds:
            tick = time.monotonic()
            try:
                action = command.recv_json(flags=zmq.NOBLOCK)
                if not isinstance(action, dict):
                    raise ValueError('Expected a flat action dictionary')
                sim.send_action(action)
                last_command = tick
                watchdog_active = False
            except zmq.Again:
                pass
            if tick - last_command > 1. and not watchdog_active:
                stopped = sim.action.copy()
                stopped[6:] = 0.
                sim.send_action(stopped)
                watchdog_active = True
                watchdog_stops += 1
            # Round cumulative endpoints so 30 frames advance 1000, not 990, milliseconds.
            dt = sim.model.opt.timestep
            ticks = round((steps + 1) / 30 / dt) - round(steps / 30 / dt)
            sim.step(ticks * dt)
            state = sim.get_observation()['state']
            values = np.r_[state[:6], state[12:15]]
            observation.send_json(dict(zip(ACTION_NAMES, map(float, values))), flags=zmq.NOBLOCK) if observation.getsockopt(zmq.EVENTS) & zmq.POLLOUT else None
            steps += 1
            time.sleep(max(0., 1 / 30 - (time.monotonic() - tick)))
    except KeyboardInterrupt:
        pass
    finally:
        stopped = sim.action.copy()
        stopped[6:] = 0.
        sim.send_action(stopped)
        command.close()
        observation.close()
        context.term()
    result = {'adapter': 'SRTP Simulation state-only bridge', 'tool': sim.tool.to_dict(),
              'physics_timestep': sim.model.opt.timestep, 'simulated_seconds': float(sim.data.time),
              'steps': steps, 'watchdog_stops': watchdog_stops, 'final_action': sim.action.tolist(),
              'final_state': sim.get_observation()['state'].tolist(), 'sockets_closed': True}
    (Path(output) / 'bridge-host.json').write_text(json.dumps(result, indent=2))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cmd-port', type=int, default=15555)
    parser.add_argument('--obs-port', type=int, default=15556)
    parser.add_argument('--seconds', type=float, default=0)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--tool', choices=tool_names(), default='claw')
    print(json.dumps(run(**vars(parser.parse_args())), indent=2))


if __name__ == '__main__':
    main()
