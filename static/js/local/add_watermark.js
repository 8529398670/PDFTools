// Add a watermark, in the browser: app/actions/add_watermark.py.
const LocalAddWatermark = {
  DEFAULTS: { text: "" , direction: "diagonal" , color: "gray" , opacity: 25 , behind: false , pages: "all" },
  FONT: "Helvetica-Bold",
  COLOURS: { gray: "0.5 0.5 0.5" , red: "0.85 0.1 0.1" , blue: "0.1 0.3 0.8" , black: "0 0 0" },
  SPAN: 0.75,
  TALLEST: 0.25,

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    if ( !options.text.trim() ) throw new Error( "words_needed" );
    const data = LocalDrawing.encode( options.text );
    const unit = LocalDrawing.textWidth( data , this.FONT );
    const pdf = LocalDrawing.open( qpdf , source );
    const chosen = LocalPages.parse( options.pages , pdf.pageRefs.length );
    const font = LocalDrawing.standardFont( pdf , this.FONT );
    const opacity = options.opacity / 100;
    const state = pdf.add( { "/Type": "/ExtGState" , "/ca": opacity , "/CA": opacity } );
    for ( const index of chosen ) {
      const ref = pdf.pageRefs[ index ];
      const [ width , height ] = LocalDrawing.seenSize( pdf , ref );
      const diagonal = options.direction === "diagonal";
      const angle = diagonal ? Math.atan2( height , width ) : 0;
      const line = diagonal ? Math.hypot( width , height ) : width;
      const size = Math.min( line * this.SPAN / unit , Math.min( width , height ) * this.TALLEST );
      const [ cos , sin ] = [ Math.cos( angle ) , Math.sin( angle ) ];
      const fontName = LocalDrawing.addResource( pdf , ref , "/Font" , "PtF" , font );
      const stateName = LocalDrawing.addResource( pdf , ref , "/ExtGState" , "PtG" , state );
      const words = "q " + LocalDrawing.numbers( ...LocalDrawing.fromSeen( pdf , ref ) ) + " cm " + [ cos , sin , -sin , cos ].map( ( value ) => value.toFixed( 6 ) ).join( " " )
        + " " + LocalDrawing.numbers( width / 2 , height / 2 ) + " cm " + stateName + " gs BT " + this.COLOURS[ options.color ] + " rg " + fontName + " " + size.toFixed( 3 )
        + " Tf " + LocalDrawing.numbers( -unit * size / 2 , -size * 0.36 ) + " Td <" + LocalDrawing.hex( data ) + "> Tj ET Q";
      LocalDrawing.wrap( pdf , ref , options.behind ? words : "" , options.behind ? "" : words );
    }
    await LocalDrawing.save( qpdf , pdf , source , work , hooks , sourceName , "watermarked" );
    return { pages: chosen.length };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalAddWatermark };
