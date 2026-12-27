"""Rich-powered terminal presentation."""

from contextlib import contextmanager

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.syntax import Syntax
from rich.text import Text

console = Console()


def show_welcome() -> None:
    console.print(
        Panel(
            "[bold white]QueryPilot[/]\n"
            "[dim]Ask questions about your database. Type 'exit' or 'quit' to stop.[/]",
            border_style="bright_blue",
            padding=(1, 2),
        )
    )


def prompt_user() -> str:
    return console.input("[bold bright_blue]You[/] [dim]>[/] ")


@contextmanager
def thinking():
    with console.status("[bold cyan]Thinking...[/]", spinner="dots"):
        yield


def show_query(query: str) -> None:
    console.print(
        Panel(
            Syntax(query, "sql", word_wrap=True),
            title="[bold cyan]Running query[/]",
            title_align="left",
            border_style="cyan",
        )
    )


def show_answer(answer: str) -> None:
    console.print(
        Panel(
            Markdown(answer),
            title="[bold green]QueryPilot[/]",
            title_align="left",
            border_style="green",
        )
    )


def show_error(error: object) -> None:
    console.print(
        Panel(
            Text(str(error), style="red"),
            title="[bold red]Error[/]",
            title_align="left",
            border_style="red",
        )
    )


def show_goodbye() -> None:
    console.print("[dim]Goodbye![/]")
