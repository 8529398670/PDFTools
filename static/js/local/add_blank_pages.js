// Add blank pages, in the browser: app/actions/add_blank_pages.py.
const LocalAddBlank = {
  DEFAULTS: { where: "each" , pages: "" , count: 1 },

  places( options , pageCount ) {
    if ( options.where === "start" ) return [ 0 ];
    if ( options.where === "end" ) return [ pageCount ];
    if ( options.where === "even" ) return pageCount % 2 ? [ pageCount ] : [];
    if ( options.where === "after" ) return LocalPages.parseChosen( options.pages , pageCount ).map( ( page ) => page + 1 );
    return Array.from( { length: pageCount } , ( _ , index ) => index + 1 );
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    const count = options.where === "even" ? 1 : options.count;
    const pdf = LocalDrawing.open( qpdf , source );
    const wanted = this.places( options , pdf.pageRefs.length );
    const places = new Set( wanted );
    const refs = [];
    const blanks = ( place ) => {
      if ( !places.has( place ) ) return;
      const like = pdf.pageRefs[ Math.max( 0 , place - 1 ) ];
      for ( let index = 0 ; index < count ; index++ ) {
        const blank = { "/Type": "/Page" , "/Resources": {} };
        for ( const key of [ "/MediaBox" , "/CropBox" , "/Rotate" ] ) {
          const value = pdf.inherited( like , key );
          if ( value !== null ) blank[ key ] = value;
        }
        refs.push( pdf.add( blank ) );
      }
    };
    blanks( 0 );
    pdf.pageRefs.forEach( ( ref , index ) => {
      refs.push( ref );
      blanks( index + 1 );
    } );
    if ( wanted.length ) LocalDrawing.setPages( pdf , refs );
    return { pages: await LocalDrawing.save( qpdf , pdf , source , work , hooks , sourceName , "blank pages" ) , added: wanted.length * count };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalAddBlank };
