import * as Plotly from "plotly.js/lib/core";
import * as bar from "plotly.js/lib/bar";
import * as scatterpolar from "plotly.js/lib/scatterpolar";
import createPlotlyComponent from "react-plotly.js/factory";

Plotly.register([bar, scatterpolar]);

export default createPlotlyComponent(Plotly);
